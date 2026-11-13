"""
etl/processar_bcb.py

Responsabilidade única: ler o arquivo bruto data/raw/bcb_sgs_series.json,
unificar as 6 séries macroeconômicas do Banco Central por data de referência e
salvar o arquivo CSV consolidado em data/processed/indicadores_macro_bcb.csv.

Uso (a partir da raiz do projeto):
    python -m etl.processar_bcb
"""

from __future__ import annotations

import argparse
from pathlib import Path

from etl.coletar_bcb import processar_arquivo_raw_bcb


def main():
    parser = argparse.ArgumentParser(
        description="Processa o JSON bruto do BCB (data/raw/bcb_sgs_series.json) para CSV em data/processed/"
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
    args = parser.parse_args()

    caminho_csv = processar_arquivo_raw_bcb(
        caminho_raw=Path(args.origem),
        pasta_saida=Path(args.saida),
    )
    if caminho_csv:
        print(f"Arquivo processado disponível em: {caminho_csv.resolve()}")


if __name__ == "__main__":
    main()
