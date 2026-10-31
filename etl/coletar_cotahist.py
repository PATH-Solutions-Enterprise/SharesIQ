"""
etl/coletar_cotahist.py

Responsabilidade única: baixar os arquivos COTAHIST (série histórica
anual ou diária de cotações da B3). Não faz parsing nem grava no banco —
isso fica para etl/parser_cotahist.py e para os repositories.

Fonte oficial:
  Anual : https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP
  Diário: https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D{ddmmaaaa}.ZIP

Uso (a partir da raiz do projeto):
    python -m etl.coletar_cotahist
    python -m etl.coletar_cotahist --anos 10 --destino ./data/raw
    python -m etl.coletar_cotahist --dia 2024-10-30 --destino ./data/raw

Idempotência: se o .ZIP já existir localmente, o download é pulado
(a menos que --forcar seja passado).
"""

import argparse
import datetime
from pathlib import Path

import requests

URL_BASE = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/"

HEADERS = {
    "accept": "*/*",
    "accept-language": "pt-BR,pt;q=0.9,en;q=0.8",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}


def nome_arquivo(ano: int) -> str:
    return f"COTAHIST_A{ano}.ZIP"


def nome_arquivo_dia(data: datetime.date) -> str:
    return f"COTAHIST_D{data.strftime('%d%m%Y')}.ZIP"


def baixar_ano(ano: int, destino: Path, forcar: bool = False, timeout: int = 60) -> bool:
    """Baixa o COTAHIST de um ano específico. Retorna True se baixou,
    False se pulou (já existia) ou falhou."""
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / nome_arquivo(ano)

    if arquivo.exists() and not forcar:
        print(f"[skip] {arquivo.name} já existe")
        return False

    url = URL_BASE + nome_arquivo(ano)
    print(f"[baixando] {url}")

    try:
        resposta = requests.get(url, headers=HEADERS, stream=True, timeout=timeout)
        resposta.raise_for_status()
    except requests.RequestException as erro:
        print(f"[erro] falha ao baixar {ano}: {erro}")
        return False

    tmp = arquivo.with_suffix(".part")
    with open(tmp, "wb") as f:
        for bloco in resposta.iter_content(chunk_size=1024 * 256):
            if bloco:
                f.write(bloco)

    tmp.replace(arquivo)
    print(f"[ok] {arquivo.name} salvo ({arquivo.stat().st_size / 1_048_576:.1f} MB)")
    return True


def baixar_dia(data: datetime.date, destino: Path, forcar: bool = False, timeout: int = 60) -> Path | None:
    """Baixa o COTAHIST diário de uma data específica (COTAHIST_Dddmmaaaa.ZIP).
    Retorna o Path do arquivo caso exista/tenha sido baixado, ou None se não disponível."""
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / nome_arquivo_dia(data)

    if arquivo.exists() and not forcar:
        print(f"[skip] {arquivo.name} já existe")
        return arquivo

    url = URL_BASE + nome_arquivo_dia(data)
    print(f"[baixando] {url}")

    try:
        resposta = requests.get(url, headers=HEADERS, stream=True, timeout=timeout)
        if resposta.status_code == 404:
            print(f"[aviso] boletim diário de {data.isoformat()} ainda não disponível na B3 (404)")
            return None
        resposta.raise_for_status()
    except requests.RequestException as erro:
        print(f"[erro] falha ao baixar dia {data.isoformat()}: {erro}")
        return None

    tmp = arquivo.with_suffix(".part")
    with open(tmp, "wb") as f:
        for bloco in resposta.iter_content(chunk_size=1024 * 256):
            if bloco:
                f.write(bloco)

    tmp.replace(arquivo)
    print(f"[ok] {arquivo.name} salvo ({arquivo.stat().st_size / 1_024:.1f} KB)")
    return arquivo


def main():
    parser = argparse.ArgumentParser(description="Baixa arquivos anuais ou diários COTAHIST da B3")
    parser.add_argument("--anos", type=int, default=10, help="quantidade de anos a baixar (padrão: 10)")
    parser.add_argument(
        "--dia",
        type=str,
        default=None,
        help="baixa apenas um pregão específico no formato YYYY-MM-DD",
    )
    parser.add_argument(
        "--destino",
        type=str,
        default="./data/raw",
        help="pasta onde salvar os .ZIP (padrão: ./data/raw)",
    )
    parser.add_argument("--forcar", action="store_true", help="baixa de novo mesmo se já existir")
    args = parser.parse_args()

    destino = Path(args.destino)

    if args.dia:
        data_alvo = datetime.date.fromisoformat(args.dia)
        baixar_dia(data_alvo, destino, forcar=args.forcar)
        return

    ano_atual = datetime.date.today().year
    anos = range(ano_atual - args.anos, ano_atual + 1)

    baixados = 0
    for ano in anos:
        if baixar_ano(ano, destino, forcar=args.forcar):
            baixados += 1

    print(f"\nConcluído: {baixados} arquivo(s) novo(s) baixado(s) em {destino.resolve()}")


if __name__ == "__main__":
    main()
