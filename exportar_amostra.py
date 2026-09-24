"""
exportar_amostra.py

Alternativa ao debugger/Data Viewer: le o COTAHIST, roda o parser e
grava os resultados em disco para inspecao direta:

  - saida/cotacoes_2024.csv  -> todos os registros, formato tabular
                                 (abre certinho no Excel)
  - saida/amostra_2024.txt   -> as primeiras N linhas, formatadas de
                                 forma legivel, para dar uma olhada
                                 rapida sem abrir outro programa

Como usar:
    python exportar_amostra.py
    python exportar_amostra.py --arquivo dados_brutos_b3/COTAHIST_A2016.ZIP --limite-amostra 50
"""

import argparse
from dataclasses import asdict, fields
from pathlib import Path

import pandas as pd

from etl.parser_cotahist import filtrar_mercado_vista, ler_arquivo_zip


def exportar(arquivo_zip: str, pasta_saida: str, limite_amostra: int) -> None:
    pasta = Path(pasta_saida)
    pasta.mkdir(parents=True, exist_ok=True)

    nome_base = Path(arquivo_zip).stem  # ex.: COTAHIST_A2024

    registros = list(filtrar_mercado_vista(ler_arquivo_zip(arquivo_zip)))
    print(f"Total de registros lidos: {len(registros)}")

    # --- CSV completo, para abrir no Excel ou reabrir com pandas ---
    df = pd.DataFrame([asdict(r) for r in registros])
    caminho_csv = pasta / f"cotacoes_{nome_base}.csv"
    df.to_csv(caminho_csv, index=False, encoding="utf-8-sig", sep=";")
    print(f"CSV completo salvo em: {caminho_csv.resolve()}")

    # --- TXT com amostra legível, um registro por bloco ---
    caminho_txt = pasta / f"amostra_{nome_base}.txt"
    nomes_campos = [campo.name for campo in fields(registros[0])]
    with open(caminho_txt, "w", encoding="utf-8") as f:
        f.write(f"Amostra de {min(limite_amostra, len(registros))} de {len(registros)} registros\n")
        f.write(f"Arquivo de origem: {arquivo_zip}\n")
        f.write("=" * 60 + "\n\n")
        for i, registro in enumerate(registros[:limite_amostra]):
            f.write(f"Registro {i + 1}\n")
            for nome_campo in nomes_campos:
                f.write(f"  {nome_campo}: {getattr(registro, nome_campo)}\n")
            f.write("\n")
    print(f"Amostra em texto salva em: {caminho_txt.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exporta o resultado do parser para CSV e TXT")
    parser.add_argument(
        "--arquivo", type=str, default="data/raw/COTAHIST_A2024.ZIP",
        help="caminho do COTAHIST_*.ZIP a processar",
    )
    parser.add_argument(
        "--saida", type=str, default="data/processed",
        help="pasta onde salvar os arquivos gerados (padrão: ./data/processed)",
    )
    parser.add_argument(
        "--limite-amostra", type=int, default=30,
        help="quantos registros incluir no .txt de amostra (padrão: 30)",
    )
    args = parser.parse_args()

    caminho_arquivo = Path(args.arquivo)
    if not caminho_arquivo.exists():
        fallback = Path("dados_brutos_b3") / caminho_arquivo.name
        if fallback.exists():
            caminho_arquivo = fallback

    exportar(str(caminho_arquivo), args.saida, args.limite_amostra)