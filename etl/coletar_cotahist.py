"""
etl/coletar_cotahist.py

Responsabilidade única: baixar os arquivos anuais COTAHIST (série
histórica de cotações da B3) dos últimos N anos. Não faz parsing nem
grava no banco — isso fica para etl/parser_cotahist.py (próximo passo)
e para os repositories.

Fonte oficial: https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP

Uso (a partir da raiz do projeto):
    python -m etl.coletar_cotahist
    python -m etl.coletar_cotahist --anos 10 --destino ./dados_brutos_b3

Idempotência: se o .ZIP do ano já existir localmente, o download é
pulado (a menos que --forcar seja passado).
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


def baixar_ano(ano: int, destino: Path, forcar: bool = False, timeout: int = 60) -> bool:
    """Baixa o COTAHIST de um ano específico. Retorna True se baixou,
    False se pulou (já existia) ou falhou."""
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / nome_arquivo(ano)
    arquivo_legado = Path("./dados_brutos_b3") / nome_arquivo(ano)

    if (arquivo.exists() or arquivo_legado.exists()) and not forcar:
        origem = arquivo if arquivo.exists() else arquivo_legado
        print(f"[skip] {origem} já existe")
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

    tmp.rename(arquivo)
    print(f"[ok] {arquivo.name} salvo ({arquivo.stat().st_size / 1_048_576:.1f} MB)")
    return True


def main():
    parser = argparse.ArgumentParser(description="Baixa arquivos anuais COTAHIST da B3")
    parser.add_argument("--anos", type=int, default=10, help="quantidade de anos a baixar (padrão: 10)")
    parser.add_argument(
        "--destino",
        type=str,
        default="./data/raw",
        help="pasta onde salvar os .ZIP (padrão: ./data/raw)",
    )
    parser.add_argument("--forcar", action="store_true", help="baixa de novo mesmo se já existir")
    args = parser.parse_args()

    ano_atual = datetime.date.today().year
    # Ano corrente ainda não fecha o período inteiro, então a janela
    # de "últimos N anos completos" começa no ano anterior.
    anos = range(ano_atual - args.anos, ano_atual + 1)

    destino = Path(args.destino)
    baixados = 0
    for ano in anos:
        if baixar_ano(ano, destino, forcar=args.forcar):
            baixados += 1

    print(f"\nConcluído: {baixados} arquivo(s) novo(s) baixado(s) em {destino.resolve()}")


if __name__ == "__main__":
    main()