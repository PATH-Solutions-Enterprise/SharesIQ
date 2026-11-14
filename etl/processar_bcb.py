"""
etl/processar_bcb.py

Responsabilidade: ler o arquivo bruto data/raw/bcb_sgs_series.json,
unificar as 6 séries macroeconômicas do Banco Central por data de referência,
salvar o arquivo CSV consolidado em data/processed/indicadores_macro_bcb.csv e
carregar os dados nas tabelas SQL (public.indicadores_macro, dw.dim_data e dw.fact_macro).

Uso (a partir da raiz do projeto):
    python -m etl.processar_bcb
    python -m etl.processar_bcb --apenas-csv
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from etl.coletar_bcb import processar_arquivo_raw_bcb
from repositories.dw_repository import obter_resumo_dw
from repositories.indicador_macro_repository import (
    obter_resumo_indicadores_macro,
    obter_ultimo_indicador_macro,
)


def main():
    parser = argparse.ArgumentParser(
        description="Processa data/raw/bcb_sgs_series.json para CSV e carrega nas tabelas SQL (public e dw)"
    )
    parser.add_argument(
        "--origem",
        type=str,
        default="./data/raw/bcb_sgs_series.json",
        help="caminho do arquivo JSON bruto do BCB (padrão: ./data/raw/bcb_sgs_series.json)",
    )
    parser.add_argument(
        "--saida",
        type=str,
        default="./data/processed",
        help="pasta onde salvar o CSV tratado (padrão: ./data/processed)",
    )
    parser.add_argument(
        "--apenas-csv",
        action="store_true",
        help="gera apenas o arquivo CSV em data/processed sem gravar no PostgreSQL",
    )
    args = parser.parse_args()

    carregar_banco = not args.apenas_csv
    caminho_csv = processar_arquivo_raw_bcb(
        caminho_raw=Path(args.origem),
        pasta_saida=Path(args.saida),
        carregar_banco=carregar_banco,
        sincronizar_dw=carregar_banco,
    )
    if caminho_csv:
        print(f"Arquivo processado disponível em: {caminho_csv.resolve()}")

    if carregar_banco:
        resumo_pub = obter_resumo_indicadores_macro()
        resumo_dw = obter_resumo_dw()
        ult = obter_ultimo_indicador_macro()
        diagnostico = {
            "schema_public_indicadores_macro": resumo_pub,
            "ultimo_indicador_consolidado": {
                "data": ult[1].isoformat() if ult and ult[1] else None,
                "selic": float(ult[2]) if ult and ult[2] is not None else None,
                "ipca": float(ult[3]) if ult and ult[3] is not None else None,
                "dolar": float(ult[4]) if ult and ult[4] is not None else None,
                "ibc_br": float(ult[5]) if ult and ult[5] is not None else None,
                "credito_total": float(ult[6]) if ult and ult[6] is not None else None,
                "inadimplencia": float(ult[7]) if ult and ult[7] is not None else None,
            } if ult else None,
            "schema_dw": {
                "total_datas_dim_data": resumo_dw["total_datas"],
                "total_fatos_macro": resumo_dw["total_fatos_macro"],
            },
        }
        print("\n=== Estado Atual das Tabelas SQL (BCB) ===")
        print(json.dumps(diagnostico, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
