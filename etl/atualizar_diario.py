"""
etl/atualizar_diario.py

Orquestrador de atualização incremental diária do SharesIQ.
Projetado para execução automatizada (GitHub Actions / Cron / CLI).

Fluxo:
  1. Descobre a última data de cotação registrada em public.cotacoes (watermark).
  2. Baixa apenas os dados novos da B3 (boletins diários COTAHIST_D ou arquivo anual
     atualizado COTAHIST_A do ano corrente) e filtra registros com data > última_data.
  3. Garante o cadastro idempotente de empresas e ativos novos.
  4. Insere/atualiza as cotações em lote (ON CONFLICT DO UPDATE).
  5. Atualiza incrementalmente os indicadores macroeconômicos via API SGS do Banco Central.
  6. Sincroniza automaticamente a camada dimensional (schema dw), se existente.

Uso:
    python -m etl.atualizar_diario
    python -m etl.atualizar_diario --dias-retroativos 7
    python -m etl.atualizar_diario --modo anual
"""

from __future__ import annotations

import argparse
import datetime
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from etl.conciliador_b3_cvm import ConciliadorB3CVM
from etl.coletar_bcb import (
    SERIES_SGS_BCB,
    coletar_series_bcb,
    persistir_series_bcb_em_lote,
)
from etl.coletar_cotahist import baixar_ano, baixar_dia, nome_arquivo
from etl.parser_cotahist import RegistroCotacao, filtrar_mercado_vista, ler_arquivo_zip
from repositories.ativo_repository import listar_ativos, obter_ou_criar_ativo
from repositories.cotacao_repository import inserir_cotacoes_em_lote, obter_ultima_data_cotacao
from repositories.dw_repository import sincronizar_dw_incremental
from repositories.empresa_repository import listar_empresas, obter_ou_criar_empresa_por_nome
from repositories.indicador_macro_repository import obter_ultima_data_macro

TAMANHO_LOTE = 2000


def _dias_uteis_entre(inicio: datetime.date, fim: datetime.date) -> list[datetime.date]:
    dias = []
    atual = inicio
    while atual <= fim:
        if atual.weekday() < 5:  # 0=Seg .. 4=Sex
            dias.append(atual)
        atual += datetime.timedelta(days=1)
    return dias


def _carregar_caches_cadastro() -> tuple[dict[str, int], dict[str, int]]:
    """Carrega em memória os mapas {nome_empresa: id} e {ticker: id}
    para evitar consultas repetitivas durante o processamento do lote."""
    mapa_empresas: dict[str, int] = {}
    for emp_id, nome, *_ in listar_empresas():
        mapa_empresas[nome.strip().upper()] = emp_id

    mapa_ativos: dict[str, int] = {}
    for atv_id, _emp_id, ticker, *_ in listar_ativos():
        mapa_ativos[ticker.strip().upper()] = atv_id

    return mapa_empresas, mapa_ativos


def _processar_registros_b3(
    registros: Iterable[RegistroCotacao],
    data_corte: datetime.date,
    mapa_empresas: dict[str, int],
    mapa_ativos: dict[str, int],
) -> int:
    lote: list[tuple] = []
    total_inseridos = 0
    conciliador: ConciliadorB3CVM | None = None

    for reg in registros:
        if reg.data_pregao <= data_corte:
            continue

        fator = Decimal(reg.fator_cotacao if reg.fator_cotacao > 0 else 1)
        fechamento_ajustado = (reg.fechamento / fator).quantize(Decimal("0.0001"))
        if fechamento_ajustado <= 0:
            continue
        nome_emp = (reg.nome_resumido_empresa or reg.ticker[:4]).strip().upper()
        ticker = reg.ticker.strip().upper()

        ativo_id = mapa_ativos.get(ticker)
        if ativo_id is None:
            if conciliador is None:
                conciliador = ConciliadorB3CVM()
            empresa_id, _ = conciliador.resolver_empresa_id(
                ticker=ticker,
                nome_resumido_b3=nome_emp,
                criar_se_nao_encontrar=True,
            )
            mapa_empresas[nome_emp] = empresa_id
            tipo_ativo = "FII" if reg.codigo_bdi == "12" else "ACAO"
            ativo_id = obter_ou_criar_ativo(
                empresa_id=empresa_id,
                ticker=ticker,
                isin=reg.codigo_isin or None,
                tipo=tipo_ativo,
                mercado="B3",
            )
            mapa_ativos[ticker] = ativo_id

        lote.append((
            ativo_id,
            reg.data_pregao,
            reg.abertura / fator,
            reg.maxima / fator,
            reg.minima / fator,
            reg.fechamento / fator,
            reg.volume_negociado,
            reg.numero_negocios,
            reg.medio / fator,
            reg.quantidade_negociada,
        ))

        if len(lote) >= TAMANHO_LOTE:
            total_inseridos += inserir_cotacoes_em_lote(lote)
            lote.clear()

    if lote:
        total_inseridos += inserir_cotacoes_em_lote(lote)
        lote.clear()

    return total_inseridos


def atualizar_b3_incremental(
    destino: Path,
    dias_retroativos_padrao: int = 5,
    modo: str = "auto",
) -> tuple[int, datetime.date]:
    hoje = datetime.date.today()
    ultima_data = obter_ultima_data_cotacao()

    if ultima_data is None:
        data_corte = hoje - datetime.timedelta(days=dias_retroativos_padrao)
        print(f"[B3] Tabela cotacoes vazia. Buscando pregões a partir de {data_corte.isoformat()}")
    else:
        data_corte = ultima_data
        print(f"[B3] Última data no banco: {data_corte.isoformat()}")

    if data_corte >= hoje:
        print("[B3] Banco já está atualizado até a data de hoje.")
        return 0, data_corte

    dias_faltantes = _dias_uteis_entre(data_corte + datetime.timedelta(days=1), hoje)
    if not dias_faltantes:
        print("[B3] Nenhum dia útil pendente entre a última data e hoje.")
        return 0, data_corte

    mapa_empresas, mapa_ativos = _carregar_caches_cadastro()
    total_inseridos = 0

    usar_diario = (modo == "diario") or (modo == "auto" and len(dias_faltantes) <= 5)

    if usar_diario:
        print(f"[B3] Tentando coleta diária para {len(dias_faltantes)} dia(s) útil(is)...")
        algum_sucesso = False
        for dia in dias_faltantes:
            caminho_zip = baixar_dia(dia, destino, forcar=True)
            if caminho_zip and caminho_zip.exists():
                algum_sucesso = True
                registros = filtrar_mercado_vista(ler_arquivo_zip(caminho_zip))
                inseridos = _processar_registros_b3(registros, data_corte, mapa_empresas, mapa_ativos)
                print(f"[B3] {dia.isoformat()}: {inseridos} cotações gravadas/atualizadas.")
                total_inseridos += inseridos

        if algum_sucesso:
            return total_inseridos, data_corte
        print("[B3] Boletins diários indisponíveis; alternando para consolidado anual do ano corrente...")

    # Fallback ou modo anual: baixa/atualiza o ZIP do(s) ano(s) envolvidos em data/raw
    anos = sorted({d.year for d in dias_faltantes})
    for ano in anos:
        baixar_ano(ano, destino, forcar=True)
        caminho_zip = destino / nome_arquivo(ano)

        if caminho_zip.exists():
            print(f"[B3] Processando {caminho_zip.name} para datas > {data_corte.isoformat()}...")
            registros = filtrar_mercado_vista(ler_arquivo_zip(caminho_zip))
            inseridos = _processar_registros_b3(registros, data_corte, mapa_empresas, mapa_ativos)
            print(f"[B3] {caminho_zip.name}: {inseridos} cotações gravadas/atualizadas.")
            total_inseridos += inseridos

    return total_inseridos, data_corte


def atualizar_bcb_incremental(dias_retroativos_padrao: int = 365 * 5) -> int:
    """Consulta a API SGS do Banco Central e persiste em lote em public.indicadores_macro."""
    hoje = datetime.date.today()
    ultima_data = obter_ultima_data_macro()
    if ultima_data is not None:
        # Recua 45 dias para capturar divulgações mensais defasadas (IPCA, IBC-Br, Crédito)
        data_inicial = ultima_data - datetime.timedelta(days=45)
    else:
        data_inicial = hoje - datetime.timedelta(days=dias_retroativos_padrao)

    if data_inicial > hoje:
        return 0

    por_data, _ = coletar_series_bcb(data_inicial=data_inicial, data_final=hoje)
    gravados = persistir_series_bcb_em_lote(por_data)
    print(f"[BCB] {gravados} data(s) macroeconômica(s) gravada(s)/atualizada(s) em lote.")
    return gravados


def main():
    parser = argparse.ArgumentParser(description="Atualização incremental diária do SharesIQ")
    parser.add_argument(
        "--destino",
        type=str,
        default="./data/raw",
        help="pasta de download de arquivos brutos (padrão: ./data/raw)",
    )
    parser.add_argument(
        "--dias-retroativos",
        type=int,
        default=5,
        help="janela inicial em dias caso a tabela ainda esteja vazia (padrão: 5)",
    )
    parser.add_argument(
        "--modo",
        choices=["auto", "diario", "anual"],
        default="auto",
        help="estratégia de download B3: auto, diario ou anual (padrão: auto)",
    )
    parser.add_argument(
        "--pular-bcb",
        action="store_true",
        help="pula a atualização de séries do Banco Central",
    )
    args = parser.parse_args()

    print("=== Iniciando atualização incremental do SharesIQ ===")
    inseridos_b3, data_corte = atualizar_b3_incremental(
        destino=Path(args.destino),
        dias_retroativos_padrao=args.dias_retroativos,
        modo=args.modo,
    )

    if not args.pular_bcb:
        atualizar_bcb_incremental()

    linhas_dw = sincronizar_dw_incremental(data_minima=data_corte)
    if linhas_dw:
        print(f"[DW] {linhas_dw} registro(s) sincronizado(s) em dw.fact_mercado.")

    print(f"=== Concluído: {inseridos_b3} cotações B3 processadas ===")


if __name__ == "__main__":
    main()
