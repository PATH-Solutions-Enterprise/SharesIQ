"""
etl/processar_cotahist.py

Responsabilidade única: ler os arquivos brutos COTAHIST_A{ano}.ZIP em data/raw/,
filtrar os registros de mercado à vista/fracionário via etl/parser_cotahist.py e
salvar os arquivos CSV tratados em data/processed/cotacoes_COTAHIST_A{ano}.csv.

Uso (a partir da raiz do projeto):
    python -m etl.processar_cotahist
    python -m etl.processar_cotahist --forcar
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import astuple, fields
from pathlib import Path

from etl.parser_cotahist import RegistroCotacao, filtrar_mercado_vista, ler_arquivo_zip


COLUNAS = [campo.name for campo in fields(RegistroCotacao)]


def processar_arquivo_zip(
    caminho_zip: Path,
    pasta_saida: Path,
    forcar: bool = False,
) -> Path | None:
    """Processa um arquivo COTAHIST_*.ZIP e grava o CSV tratado correspondente.
    Se o CSV de destino já existir e forcar=False, pula o reprocessamento."""
    pasta_saida.mkdir(parents=True, exist_ok=True)
    nome_base = caminho_zip.stem  # ex.: COTAHIST_A2024
    caminho_csv = pasta_saida / f"cotacoes_{nome_base}.csv"

    if caminho_csv.exists() and not forcar:
        print(f"[skip] {caminho_csv.name} já existe")
        return caminho_csv

    tmp_csv = caminho_csv.with_suffix(".csv.part")
    total = 0

    with open(tmp_csv, mode="w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
        escritor.writerow(COLUNAS)
        for registro in filtrar_mercado_vista(ler_arquivo_zip(caminho_zip)):
            escritor.writerow(astuple(registro))
            total += 1

    tmp_csv.replace(caminho_csv)
    tamanho_mb = caminho_csv.stat().st_size / 1_048_576
    print(f"[ok] {caminho_csv.name}: {total} registros salvos ({tamanho_mb:.1f} MB)")
    return caminho_csv


def main():
    parser = argparse.ArgumentParser(
        description="Processa todos os arquivos COTAHIST em data/raw para CSV em data/processed"
    )
    parser.add_argument(
        "--origem",
        type=str,
        default="./data/raw",
        help="pasta contendo os arquivos COTAHIST_*.ZIP (padrão: ./data/raw)",
    )
    parser.add_argument(
        "--saida",
        type=str,
        default="./data/processed",
        help="pasta onde salvar os CSVs tratados (padrão: ./data/processed)",
    )
    parser.add_argument(
        "--forcar",
        action="store_true",
        help="reprocessa mesmo se o CSV já existir em data/processed",
    )
    args = parser.parse_args()

    pasta_origem = Path(args.origem)
    pasta_saida = Path(args.saida)

    arquivos_zip = sorted(pasta_origem.glob("COTAHIST_*.ZIP"))
    if not arquivos_zip:
        print(f"Nenhum arquivo COTAHIST_*.ZIP encontrado em {pasta_origem.resolve()}")
        return

    print(f"Encontrados {len(arquivos_zip)} arquivo(s) em {pasta_origem}:")
    for caminho_zip in arquivos_zip:
        processar_arquivo_zip(caminho_zip, pasta_saida, forcar=args.forcar)

    print(f"\nProcessamento concluído em {pasta_saida.resolve()}")


if __name__ == "__main__":
    main()

