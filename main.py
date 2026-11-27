"""
main.py — Orquestrador Reexecutável do Pipeline ETL e Data Warehouse do SharesIQ.

Executa de forma idempotente (reexecutável sem duplicação de dados) todo o fluxo
exigido na Etapa 2:
  1. Extração, Transformação e Carga do Banco Central (API SGS -> public.indicadores_macro)
  2. Extração, Transformação e Carga da CVM (Cadastro + DFP -> public.empresas e public.fundamentos)
  3. Extração, Transformação, Conciliação B3 <-> CVM e Carga de Cotações (COTAHIST -> public.ativos e public.cotacoes)
  4. Sincronização do Data Warehouse Dimensional em Esquema Estrela (schema dw)
  5. Validação Pós-Carga e Auditoria de Qualidade dos Dados (etl/validar_dw.py)

Modos de execução:
    python main.py                  # Execução completa (10 anos: 2016-2026)
    python main.py --demo           # Demonstração rápida (~15s usando cache local + últimos 2 anos B3)
    python main.py --apenas-validar # Executa apenas a bateria de validação sobre o DW atual
"""

from __future__ import annotations

import argparse
import datetime
from pathlib import Path
import time

from etl.coletar_bcb import integralizar_base_bcb, processar_arquivo_raw_bcb
from etl.coletar_cotahist import baixar_ano
from etl.conciliador_b3_cvm import carregar_cotacoes_b3_conciliadas
from etl.processar_cotahist import processar_arquivo_zip
from etl.processar_cvm import integralizar_base_cvm
from etl.validar_dw import executar_validacao_dw, imprimir_relatorio_validacao


def executar_pipeline_completo(
    anos_historico: int = 10,
    anos_b3_carga: int | None = None,
    usar_cache_bcb: bool = False,
    forcar_download: bool = False,
    pasta_raw: Path = Path("./data/raw"),
    pasta_processed: Path = Path("./data/processed"),
) -> dict[str, object]:
    inicio_ts = time.perf_counter()

    print("=" * 76)
    print("SHARESIQ — PIPELINE ETL REEXECUTÁVEL & CARGA DO DATA WAREHOUSE")
    print("=" * 76)

    # ------------------------------------------------------------------
    # ETAPA 1: BANCO CENTRAL DO BRASIL (API SGS -> Macro)
    # ------------------------------------------------------------------
    print("\n[1/4] Processando Indicadores Macroeconômicos (Banco Central - SGS)...")
    arquivo_raw_bcb = pasta_raw / "bcb_sgs_series.json"
    if usar_cache_bcb and arquivo_raw_bcb.exists() and not forcar_download:
        processar_arquivo_raw_bcb(
            caminho_raw=arquivo_raw_bcb,
            pasta_saida=pasta_processed,
            carregar_banco=True,
            sincronizar_dw=False,
        )
    else:
        try:
            integralizar_base_bcb(
                anos_historico=anos_historico,
                modo_incremental=False,
                sincronizar_dw=False,
                destino_raw=pasta_raw,
                destino_processed=pasta_processed,
            )
        except Exception as exc:
            if arquivo_raw_bcb.exists():
                print(f"[BCB] Aviso de rede ({exc}); utilizando snapshot bruto local {arquivo_raw_bcb}...")
                processar_arquivo_raw_bcb(
                    caminho_raw=arquivo_raw_bcb,
                    pasta_saida=pasta_processed,
                    carregar_banco=True,
                    sincronizar_dw=False,
                )
            else:
                raise

    # ------------------------------------------------------------------
    # ETAPA 2: CVM (Cadastro de Companhias Abertas + Demonstrações DFP)
    # ------------------------------------------------------------------
    print("\n[2/4] Processando Cadastro Institucional e Fundamentos (CVM - DFP)...")
    integralizar_base_cvm(
        pasta_raw=pasta_raw,
        pasta_processed=pasta_processed,
        anos=anos_historico,
        forcar_download=forcar_download,
        forcar_reprocessamento=False,
        carregar_banco=True,
        sincronizar_dw=False,
    )

    # ------------------------------------------------------------------
    # ETAPA 3: B3 (COTAHIST + Conciliador de Entidades B3 <-> CVM + DW)
    # ------------------------------------------------------------------
    print("\n[3/4] Processando Série Histórica B3, Conciliação CVM e Carga no DW...")
    csvs_b3 = sorted(pasta_processed.glob("cotacoes_COTAHIST_A*.csv"))
    if not csvs_b3 or forcar_download:
        zips_b3 = sorted(pasta_raw.glob("COTAHIST_A*.ZIP"))
        if not zips_b3 or forcar_download:
            ano_atual = datetime.date.today().year
            for ano in range(ano_atual - anos_historico, ano_atual + 1):
                baixar_ano(ano, pasta_raw, forcar=forcar_download)
            zips_b3 = sorted(pasta_raw.glob("COTAHIST_A*.ZIP"))
        for z in zips_b3:
            processar_arquivo_zip(z, pasta_processed, forcar=forcar_download)

    resumo_b3_dw = carregar_cotacoes_b3_conciliadas(
        pasta_processed=pasta_processed,
        anos_recentes=anos_b3_carga,
        incluir_fiis=False,
        limpar_antes=False,
        sincronizar_dw=True,
    )

    # ------------------------------------------------------------------
    # ETAPA 4: VALIDAÇÃO PÓS-CARGA DO DATA WAREHOUSE
    # ------------------------------------------------------------------
    print("\n[4/4] Executando Validação Pós-Carga e Auditoria do Data Warehouse...")
    relatorio_validacao = executar_validacao_dw(
        salvar_relatorio=True,
        pasta_saida=pasta_processed,
    )
    imprimir_relatorio_validacao(relatorio_validacao)

    duracao = round(time.perf_counter() - inicio_ts, 2)
    print(f"\nPipeline concluído com sucesso em {duracao}s.")

    return {
        "duracao_segundos": duracao,
        "resumo_carga_dw": resumo_b3_dw.get("schema_dw"),
        "validacao": relatorio_validacao,
    }


def _construir_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Orquestrador reexecutável do ETL e Data Warehouse do SharesIQ"
    )
    parser.add_argument(
        "--anos",
        type=int,
        default=10,
        help="janela histórica em anos para extração das fontes (padrão: 10)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="modo rápido de demonstração: usa snapshots locais e reprocessa os 2 últimos anos da B3 + CVM + BCB + validação",
    )
    parser.add_argument(
        "--apenas-validar",
        action="store_true",
        help="executa somente as verificações SQL de qualidade e integridade do Data Warehouse",
    )
    parser.add_argument(
        "--amostra",
        action="store_true",
        help="executa o ETL real de 1 ano bruto direto para o schema isolado 'dw_amostra' sem alterar 'public' ou 'dw'",
    )
    parser.add_argument(
        "--ano-amostra",
        type=int,
        default=2025,
        help="ano usado com --amostra (padrão: 2025)",
    )
    parser.add_argument(
        "--limpar-amostra",
        action="store_true",
        help="esvazia o schema 'dw_amostra' (0 linhas) para demonstrar a tabela vazia no pgAdmin antes do ETL",
    )
    parser.add_argument(
        "--forcar-download",
        action="store_true",
        help="força novo download dos arquivos brutos nas fontes externas (B3, CVM e BCB)",
    )
    return parser


def main():
    args = _construir_cli().parse_args()

    if args.limpar_amostra:
        from etl.amostra_etl import preparar_schema_amostra

        preparar_schema_amostra(apenas_vazio=True)
        return

    if args.amostra:
        from etl.amostra_etl import executar_etl_amostra

        executar_etl_amostra(ano=args.ano_amostra)
        return

    if args.apenas_validar:
        relatorio = executar_validacao_dw(salvar_relatorio=True)
        imprimir_relatorio_validacao(relatorio)
        if not relatorio["aprovado"]:
            raise SystemExit(1)
        return

    executar_pipeline_completo(
        anos_historico=args.anos,
        anos_b3_carga=2 if args.demo else None,
        usar_cache_bcb=args.demo,
        forcar_download=args.forcar_download,
    )


if __name__ == "__main__":
    main()
