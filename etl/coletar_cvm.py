"""
etl/coletar_cvm.py

Responsabilidade única: baixar os arquivos oficiais da CVM no Portal de Dados Abertos:
  1. Cadastro de Companhias Abertas (cad_cia_aberta.csv)
  2. Demonstrações Financeiras Padronizadas Anuais (dfp_cia_aberta_{ano}.zip)

Fonte oficial:
  Cadastro : https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv
  DFP Anual: https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_{ano}.zip

Uso (a partir da raiz do projeto):
    python -m etl.coletar_cvm
    python -m etl.coletar_cvm --anos 10 --destino ./data/raw
"""

from __future__ import annotations

import argparse
import datetime
from pathlib import Path

import requests

URL_BASE_DFP = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/"
URL_CADASTRO_CVM = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"

HEADERS = {
    "accept": "*/*",
    "accept-language": "pt-BR,pt;q=0.9,en;q=0.8",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}


def nome_arquivo_dfp(ano: int) -> str:
    return f"dfp_cia_aberta_{ano}.zip"


def baixar_cadastro_cvm(destino: Path, forcar: bool = False, timeout: int = 60) -> Path | None:
    """Baixa o arquivo cad_cia_aberta.csv da CVM com CNPJ, razão social e setor das companhias."""
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / "cad_cia_aberta.csv"

    if arquivo.exists() and not forcar:
        print(f"[skip] {arquivo.name} já existe")
        return arquivo

    print(f"[baixando] {URL_CADASTRO_CVM}")
    try:
        resposta = requests.get(URL_CADASTRO_CVM, headers=HEADERS, stream=True, timeout=timeout)
        resposta.raise_for_status()
    except requests.RequestException as erro:
        print(f"[erro] falha ao baixar cadastro CVM: {erro}")
        return None

    tmp = arquivo.with_suffix(".csv.part")
    with open(tmp, "wb") as f:
        for bloco in resposta.iter_content(chunk_size=1024 * 256):
            if bloco:
                f.write(bloco)

    tmp.replace(arquivo)
    print(f"[ok] {arquivo.name} salvo ({arquivo.stat().st_size / 1_024:.1f} KB)")
    return arquivo


def baixar_dfp_ano(ano: int, destino: Path, forcar: bool = False, timeout: int = 90) -> bool:
    """Baixa o arquivo dfp_cia_aberta_{ano}.zip de um exercício específico.
    Retorna True se baixou novo arquivo, False se já existia ou não estava disponível."""
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / nome_arquivo_dfp(ano)

    if arquivo.exists() and not forcar:
        print(f"[skip] {arquivo.name} já existe")
        return False

    url = URL_BASE_DFP + nome_arquivo_dfp(ano)
    print(f"[baixando] {url}")

    try:
        resposta = requests.get(url, headers=HEADERS, stream=True, timeout=timeout)
        if resposta.status_code == 404:
            print(f"[aviso] DFP do ano {ano} ainda não disponível na CVM (404)")
            return False
        resposta.raise_for_status()
    except requests.RequestException as erro:
        print(f"[erro] falha ao baixar DFP {ano}: {erro}")
        return False

    tmp = arquivo.with_suffix(".zip.part")
    with open(tmp, "wb") as f:
        for bloco in resposta.iter_content(chunk_size=1024 * 256):
            if bloco:
                f.write(bloco)

    tmp.replace(arquivo)
    print(f"[ok] {arquivo.name} salvo ({arquivo.stat().st_size / 1_048_576:.2f} MB)")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Baixa o cadastro de companhias abertas e os arquivos anuais DFP da CVM"
    )
    parser.add_argument(
        "--anos",
        type=int,
        default=10,
        help="quantidade de anos retroativos a baixar (padrão: 10)",
    )
    parser.add_argument(
        "--destino",
        type=str,
        default="./data/raw",
        help="pasta onde salvar os arquivos da CVM (padrão: ./data/raw)",
    )
    parser.add_argument(
        "--forcar",
        action="store_true",
        help="baixa novamente mesmo se o arquivo já existir em data/raw",
    )
    args = parser.parse_args()

    destino = Path(args.destino)
    baixar_cadastro_cvm(destino, forcar=args.forcar)

    ano_atual = datetime.date.today().year
    anos = range(ano_atual - args.anos, ano_atual + 1)

    baixados = 0
    for ano in anos:
        if baixar_dfp_ano(ano, destino, forcar=args.forcar):
            baixados += 1

    print(f"\nConcluído: {baixados} arquivo(s) DFP novo(s) baixado(s) em {destino.resolve()}")


if __name__ == "__main__":
    main()
