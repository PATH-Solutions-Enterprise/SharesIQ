"""
etl/coletar_bcb.py

Pipeline de Extração, Transformação e Carga (ETL) dos indicadores macroeconômicos
do Banco Central do Brasil via API pública do SGS (Sistema Gerenciador de Séries Temporais).

Fluxo de Integralização:
  1. Consulta as 6 séries oficiais do SGS/BCB em janelas de até 5 anos (respeitando
     o limite de 10 anos por requisição imposto pelo Banco Central para séries diárias).
  2. Salva cópia bruta auditável em data/raw/bcb_sgs_series.json.
  3. Consolida e alinha todas as variáveis por data de referência (YYYY-MM-DD).
  4. Faz upsert em lote na tabela operacional public.indicadores_macro.
  5. Garante e sincroniza o Data Warehouse dimensional (dw.dim_data e dw.fact_macro).

Uso:
    python -m etl.coletar_bcb
    python -m etl.coletar_bcb --data-inicio 2020-01-01
    python -m etl.coletar_bcb --anos 5
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import time

import requests

from repositories.dw_repository import (
    garantir_schema_dw,
    obter_resumo_dw,
    sincronizar_dw_incremental,
)
from repositories.indicador_macro_repository import (
    inserir_indicadores_macro_em_lote,
    obter_resumo_indicadores_macro,
    obter_ultima_data_macro,
    obter_ultimo_indicador_macro,
)


CATALOGO_SERIES_SGS: dict[str, dict[str, object]] = {
    "selic": {
        "codigo": 432,
        "periodicidade": "diaria",
        "unidade": "% a.a.",
        "descricao": "Taxa de juros - Meta Selic definida pelo Copom",
    },
    "ipca": {
        "codigo": 433,
        "periodicidade": "mensal",
        "unidade": "% a.m.",
        "descricao": "Índice Nacional de Preços ao Consumidor Amplo (IPCA) - Variação mensal",
    },
    "dolar": {
        "codigo": 1,
        "periodicidade": "diaria",
        "unidade": "R$/US$",
        "descricao": "Taxa de câmbio - Livre - Dólar americano (venda) - PTAX",
    },
    "ibc_br": {
        "codigo": 24363,
        "periodicidade": "mensal",
        "unidade": "Índice (2002=100)",
        "descricao": "Índice de Atividade Econômica do Banco Central (IBC-Br) com ajuste sazonal",
    },
    "credito_total": {
        "codigo": 20539,
        "periodicidade": "mensal",
        "unidade": "R$ milhões",
        "descricao": "Saldo da carteira de crédito com recursos livres - Total",
    },
    "inadimplencia": {
        "codigo": 21082,
        "periodicidade": "mensal",
        "unidade": "%",
        "descricao": "Taxa de inadimplência da carteira de crédito com recursos livres - Total",
    },
}

SERIES_SGS_BCB: dict[str, int] = {
    campo: int(meta["codigo"]) for campo, meta in CATALOGO_SERIES_SGS.items()
}

URL_BASE_SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
JANELA_MAXIMA_DIAS = 1800  # ~4,9 anos por requisição (limite do BCB para séries diárias é 10 anos)
TAMANHO_LOTE_MACRO = 1000
CABECALHOS_HTTP = {
    "Accept": "application/json",
    "User-Agent": "SharesIQ-ETL/1.0 ( Financial Intelligence Platform; +https://api.bcb.gov.br )",
}


def _dividir_intervalo_datas(
    data_inicial: datetime.date,
    data_final: datetime.date,
    max_dias: int = JANELA_MAXIMA_DIAS,
) -> list[tuple[datetime.date, datetime.date]]:
    """Divide um período longo em sub-intervalos menores para respeitar o limite da API SGS."""
    if data_inicial > data_final:
        return []

    janelas: list[tuple[datetime.date, datetime.date]] = []
    cursor_ini = data_inicial
    while cursor_ini <= data_final:
        cursor_fim = min(cursor_ini + datetime.timedelta(days=max_dias - 1), data_final)
        janelas.append((cursor_ini, cursor_fim))
        cursor_ini = cursor_fim + datetime.timedelta(days=1)

    return janelas


def _requisitar_json_sgs(
    sessao: requests.Session,
    codigo_sgs: int,
    data_ini: datetime.date,
    data_fim: datetime.date,
    tentativas: int = 3,
) -> list[dict]:
    str_ini = data_ini.strftime("%d/%m/%Y")
    str_fim = data_fim.strftime("%d/%m/%Y")
    url = f"{URL_BASE_SGS.format(codigo=codigo_sgs)}?formato=json&dataInicial={str_ini}&dataFinal={str_fim}"

    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            resposta = sessao.get(url, headers=CABECALHOS_HTTP, timeout=30)
            if resposta.status_code == 200:
                conteudo = resposta.json()
                return conteudo if isinstance(conteudo, list) else []
            if resposta.status_code in (400, 404, 406):
                return []
        except Exception as exc:
            ultimo_erro = exc

        if tentativa < tentativas:
            time.sleep(1.0 * tentativa)

    if ultimo_erro:
        raise RuntimeError(
            f"Falha ao consultar série SGS {codigo_sgs} ({str_ini} a {str_fim}): {ultimo_erro}"
        ) from ultimo_erro
    return []


def coletar_series_bcb(
    data_inicial: datetime.date,
    data_final: datetime.date | None = None,
    destino_raw: Path | None = Path("./data/raw"),
) -> tuple[dict[datetime.date, dict[str, Decimal]], dict[str, int]]:
    """Coleta todas as 6 séries do SGS/BCB no intervalo especificado.

    Retorna:
      - por_data: dicionário {data: {campo: Decimal}}
      - contagem_por_serie: dicionário {campo: quantidade_de_pontos_validos}
    """
    hoje = datetime.date.today()
    fim = data_final or hoje
    if data_inicial > fim:
        return {}, {campo: 0 for campo in SERIES_SGS_BCB}

    janelas = _dividir_intervalo_datas(data_inicial, fim)
    por_data: dict[datetime.date, dict[str, Decimal]] = defaultdict(dict)
    contagem_por_serie: dict[str, int] = {campo: 0 for campo in SERIES_SGS_BCB}
    bruto_serializavel: dict[str, list[dict[str, str]]] = defaultdict(list)

    print(
        f"[BCB] Consultando 6 séries na API SGS ({data_inicial.strftime('%d/%m/%Y')} "
        f"a {fim.strftime('%d/%m/%Y')}) em {len(janelas)} janela(s)..."
    )

    with requests.Session() as sessao:
        for nome_campo, meta in CATALOGO_SERIES_SGS.items():
            codigo_sgs = int(meta["codigo"])
            pontos_serie = 0

            for jan_ini, jan_fim in janelas:
                try:
                    itens = _requisitar_json_sgs(sessao, codigo_sgs, jan_ini, jan_fim)
                except Exception as erro:
                    print(f"[BCB] Aviso na série {nome_campo} (#{codigo_sgs}): {erro}")
                    continue

                for item in itens:
                    if not isinstance(item, dict):
                        continue
                    data_str = item.get("data")
                    valor_str = item.get("valor")
                    if not data_str or valor_str in (None, "", "-"):
                        continue

                    try:
                        dt = datetime.datetime.strptime(data_str.strip(), "%d/%m/%Y").date()
                        valor_dec = Decimal(str(valor_str).strip().replace(",", "."))
                    except (ValueError, InvalidOperation):
                        continue

                    por_data[dt][nome_campo] = valor_dec
                    bruto_serializavel[nome_campo].append(
                        {"data": dt.isoformat(), "valor": str(valor_dec)}
                    )
                    pontos_serie += 1

            contagem_por_serie[nome_campo] = pontos_serie
            print(
                f"  • Série #{codigo_sgs:<5} ({nome_campo:<14}): "
                f"{pontos_serie:>5} observações válidas"
            )

    if destino_raw is not None and por_data:
        try:
            destino_raw.mkdir(parents=True, exist_ok=True)
            arquivo_raw = destino_raw / "bcb_sgs_series.json"
            payload_raw = {
                "extraido_em": datetime.datetime.now().isoformat(),
                "data_inicial": data_inicial.isoformat(),
                "data_final": fim.isoformat(),
                "contagem_por_serie": contagem_por_serie,
                "series": dict(bruto_serializavel),
            }
            arquivo_raw.write_text(
                json.dumps(payload_raw, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"[BCB] Snapshot bruto salvo em: {arquivo_raw}")
        except Exception as exc:
            print(f"[BCB] Aviso: não foi possível salvar snapshot em disco: {exc}")

    return por_data, contagem_por_serie


def persistir_series_bcb_em_lote(por_data: dict[datetime.date, dict[str, Decimal]]) -> int:
    """Converte o mapa {data: {campo: valor}} em tuplas ordenadas e faz upsert em lote
    em public.indicadores_macro."""
    if not por_data:
        return 0

    datas_ordenadas = sorted(por_data.keys())
    lote: list[tuple] = []
    total_gravados = 0

    for dt in datas_ordenadas:
        valores = por_data[dt]
        lote.append((
            dt,
            valores.get("selic"),
            valores.get("ipca"),
            valores.get("dolar"),
            valores.get("ibc_br"),
            valores.get("credito_total"),
            valores.get("inadimplencia"),
        ))
        if len(lote) >= TAMANHO_LOTE_MACRO:
            total_gravados += inserir_indicadores_macro_em_lote(lote)
            lote.clear()

    if lote:
        total_gravados += inserir_indicadores_macro_em_lote(lote)
        lote.clear()

    return total_gravados


COLUNAS_CSV_BCB = [
    "data",
    "selic",
    "ipca",
    "dolar",
    "ibc_br",
    "credito_total",
    "inadimplencia",
]


def salvar_csv_processado_bcb(
    por_data: dict[datetime.date, dict[str, Decimal]],
    pasta_saida: Path = Path("./data/processed"),
    nome_arquivo: str = "indicadores_macro_bcb.csv",
) -> Path | None:
    """Salva o dicionário consolidado por data em um arquivo CSV tratado em data/processed/."""
    if not por_data:
        return None

    pasta_saida.mkdir(parents=True, exist_ok=True)
    caminho_csv = pasta_saida / nome_arquivo
    tmp_csv = caminho_csv.with_suffix(".csv.part")

    datas_ordenadas = sorted(por_data.keys())
    with open(tmp_csv, mode="w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
        escritor.writerow(COLUNAS_CSV_BCB)
        for dt in datas_ordenadas:
            valores = por_data[dt]
            escritor.writerow([
                dt.isoformat(),
                valores.get("selic", ""),
                valores.get("ipca", ""),
                valores.get("dolar", ""),
                valores.get("ibc_br", ""),
                valores.get("credito_total", ""),
                valores.get("inadimplencia", ""),
            ])

    tmp_csv.replace(caminho_csv)
    tamanho_kb = caminho_csv.stat().st_size / 1024
    print(
        f"[BCB -> PROCESSED] {caminho_csv}: {len(datas_ordenadas)} linhas salvas ({tamanho_kb:.1f} KB)"
    )
    return caminho_csv


def processar_arquivo_raw_bcb(
    caminho_raw: Path = Path("./data/raw/bcb_sgs_series.json"),
    pasta_saida: Path = Path("./data/processed"),
    carregar_banco: bool = False,
    sincronizar_dw: bool = True,
) -> Path | None:
    """Lê o arquivo bruto data/raw/bcb_sgs_series.json, unifica as 6 séries por data,
    gera o arquivo tratado data/processed/indicadores_macro_bcb.csv e, opcionalmente,
    persiste os registros nas tabelas SQL (public.indicadores_macro e dw.fact_macro)."""
    if not caminho_raw.exists():
        raise FileNotFoundError(f"Arquivo bruto não encontrado: {caminho_raw}")

    conteudo = json.loads(caminho_raw.read_text(encoding="utf-8"))
    series_dict = conteudo.get("series", {})
    por_data: dict[datetime.date, dict[str, Decimal]] = defaultdict(dict)

    for nome_campo in SERIES_SGS_BCB:
        for item in series_dict.get(nome_campo, []):
            data_str = item.get("data")
            valor_str = item.get("valor")
            if not data_str or valor_str in (None, "", "-"):
                continue
            dt = datetime.date.fromisoformat(data_str)
            por_data[dt][nome_campo] = Decimal(str(valor_str))

    caminho_csv = salvar_csv_processado_bcb(por_data, pasta_saida=pasta_saida)

    if carregar_banco and por_data:
        datas_gravadas = persistir_series_bcb_em_lote(por_data)
        print(f"[BCB -> PUBLIC] {datas_gravadas} datas carregadas em public.indicadores_macro.")
        if sincronizar_dw:
            garantir_schema_dw()
            dt_min = min(por_data.keys())
            sincronizar_dw_incremental(data_minima=dt_min)
            resumo_dw = obter_resumo_dw()
            print(
                f"[BCB -> DW] Sincronização concluída: {resumo_dw['total_fatos_macro']} registros "
                f"em dw.fact_macro e {resumo_dw['total_datas']} datas em dw.dim_data."
            )

    return caminho_csv


def integralizar_base_bcb(
    data_inicial: datetime.date | None = None,
    data_final: datetime.date | None = None,
    anos_historico: int = 10,
    modo_incremental: bool = False,
    sincronizar_dw: bool = True,
    destino_raw: Path | None = Path("./data/raw"),
    destino_processed: Path | None = Path("./data/processed"),
) -> dict[str, object]:
    """Executa o fluxo completo de integralização dos dados do BCB nas camadas
    operacional (public.indicadores_macro) e analítica (dw.fact_macro & dw.dim_data)."""
    hoje = datetime.date.today()
    fim = data_final or hoje

    if data_inicial is not None:
        inicio = data_inicial
    elif modo_incremental:
        ultima = obter_ultima_data_macro()
        # Recua 45 dias a partir da última data para capturar divulgações mensais defasadas (IPCA, IBC-Br, Crédito)
        inicio = (ultima - datetime.timedelta(days=45)) if ultima else datetime.date(hoje.year - anos_historico, 1, 1)
    else:
        inicio = datetime.date(hoje.year - anos_historico, 1, 1)

    por_data, contagem_por_serie = coletar_series_bcb(
        data_inicial=inicio,
        data_final=fim,
        destino_raw=destino_raw,
    )

    caminho_csv = None
    if destino_processed is not None and por_data:
        caminho_csv = salvar_csv_processado_bcb(por_data, pasta_saida=destino_processed)

    datas_gravadas = persistir_series_bcb_em_lote(por_data)
    print(f"[BCB -> PUBLIC] {datas_gravadas} datas integralizadas em public.indicadores_macro.")

    resumo_dw = None
    if sincronizar_dw:
        garantir_schema_dw()
        sincronizar_dw_incremental(data_minima=inicio)
        resumo_dw = obter_resumo_dw()
        print(
            f"[BCB -> DW] Sincronização concluída: {resumo_dw['total_fatos_macro']} registros "
            f"em dw.fact_macro e {resumo_dw['total_datas']} datas em dw.dim_data."
        )

    resumo_public = obter_resumo_indicadores_macro()
    ultimo_registro = obter_ultimo_indicador_macro()

    return {
        "periodo_consultado": {
            "data_inicial": inicio.isoformat(),
            "data_final": fim.isoformat(),
        },
        "observacoes_coletadas_api": contagem_por_serie,
        "datas_processadas_lote": datas_gravadas,
        "schema_public": resumo_public,
        "ultimo_indicador": {
            "data": ultimo_registro[1].isoformat() if ultimo_registro and ultimo_registro[1] else None,
            "selic": float(ultimo_registro[2]) if ultimo_registro and ultimo_registro[2] is not None else None,
            "ipca": float(ultimo_registro[3]) if ultimo_registro and ultimo_registro[3] is not None else None,
            "dolar": float(ultimo_registro[4]) if ultimo_registro and ultimo_registro[4] is not None else None,
            "ibc_br": float(ultimo_registro[5]) if ultimo_registro and ultimo_registro[5] is not None else None,
            "credito_total": float(ultimo_registro[6]) if ultimo_registro and ultimo_registro[6] is not None else None,
            "inadimplencia": float(ultimo_registro[7]) if ultimo_registro and ultimo_registro[7] is not None else None,
        } if ultimo_registro else None,
        "schema_dw": resumo_dw,
    }


def _construir_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Integraliza a base macroeconômica do SharesIQ via API SGS do Banco Central."
    )
    parser.add_argument(
        "--data-inicio",
        type=str,
        default=None,
        help="Data inicial no formato YYYY-MM-DD (ex: 2020-01-01).",
    )
    parser.add_argument(
        "--data-fim",
        type=str,
        default=None,
        help="Data final no formato YYYY-MM-DD (padrão: hoje).",
    )
    parser.add_argument(
        "--anos",
        type=int,
        default=5,
        help="Quantidade de anos históricos para integralizar caso --data-inicio não seja informado (padrão: 5).",
    )
    parser.add_argument(
        "--incremental",
        action="store_true",
        help="Atualiza apenas a janela recente a partir da última data gravada no banco.",
    )
    return parser


def main():
    args = _construir_cli().parse_args()
    dt_ini = datetime.date.fromisoformat(args.data_inicio) if args.data_inicio else None
    dt_fim = datetime.date.fromisoformat(args.data_fim) if args.data_fim else None

    resultado = integralizar_base_bcb(
        data_inicial=dt_ini,
        data_final=dt_fim,
        anos_historico=args.anos,
        modo_incremental=args.incremental,
        sincronizar_dw=True,
    )
    print("\n=== Resumo da Integralização BCB (SGS) ===")
    print(json.dumps(resultado, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
