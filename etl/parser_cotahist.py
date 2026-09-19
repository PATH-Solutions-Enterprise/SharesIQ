"""
etl/parser_cotahist.py

Responsabilidade única: ler os arquivos COTAHIST (baixados por
etl/coletar_cotahist.py) e converter cada linha do registro tipo "01"
(cotação de um papel-mercado em um pregão) em um objeto RegistroCotacao
já tipado (Decimal para preços, date para datas). Não grava no banco —
isso fica para o módulo de carga, que usa os repositories.

Layout oficial (COTAHIST.AAAA.TXT, registros de 245 bytes):
  https://www.b3.com.br/data/files/33/67/B9/50/D84057102C784E47AC094EA8/SeriesHistoricas_Layout.pdf

Uso:
    from etl.parser_cotahist import ler_arquivo_zip, filtrar_mercado_vista

    for registro in filtrar_mercado_vista(ler_arquivo_zip("dados_brutos_b3/COTAHIST_A2024.ZIP")):
        print(registro.ticker, registro.data_pregao, registro.fechamento)
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator

TAMANHO_REGISTRO = 245
ENCODING = "latin-1"  # arquivo B3 usa acentuação em ISO-8859-1

# Tipos de mercado (TPMERC) que representam ações/FIIs negociados à
# vista — o recorte relevante para o schema atual (tabela cotacoes).
# 010 = mercado à vista | 020 = mercado fracionário
MERCADOS_VISTA = {"010", "020"}


@dataclass
class RegistroCotacao:
    tipo_registro: str
    data_pregao: date
    codigo_bdi: str
    ticker: str
    tipo_mercado: str
    nome_resumido_empresa: str
    especificacao: str
    moeda_referencia: str
    abertura: Decimal
    maxima: Decimal
    minima: Decimal
    medio: Decimal
    fechamento: Decimal
    melhor_compra: Decimal
    melhor_venda: Decimal
    numero_negocios: int
    quantidade_negociada: int
    volume_negociado: Decimal
    fator_cotacao: int
    codigo_isin: str


def _campo(linha: str, inicio: int, fim: int) -> str:
    return linha[inicio - 1 : fim].strip()


def _preco(linha: str, inicio: int, fim: int) -> Decimal:
    bruto = _campo(linha, inicio, fim)
    if not bruto or not bruto.lstrip("-").isdigit():
        return Decimal("0")
    return Decimal(bruto) / Decimal("100")


def _data(linha: str, inicio: int, fim: int) -> date:
    bruto = _campo(linha, inicio, fim)
    return date(int(bruto[0:4]), int(bruto[4:6]), int(bruto[6:8]))


def parsear_linha(linha: str) -> RegistroCotacao | None:
    if len(linha) < TAMANHO_REGISTRO:
        return None

    tipo_registro = _campo(linha, 1, 2)
    if tipo_registro != "01":
        return None

    return RegistroCotacao(
        tipo_registro=tipo_registro,
        data_pregao=_data(linha, 3, 10),
        codigo_bdi=_campo(linha, 11, 12),
        ticker=_campo(linha, 13, 24),
        tipo_mercado=_campo(linha, 25, 27),
        nome_resumido_empresa=_campo(linha, 28, 39),
        especificacao=_campo(linha, 40, 49),
        moeda_referencia=_campo(linha, 53, 56),
        abertura=_preco(linha, 57, 69),
        maxima=_preco(linha, 70, 82),
        minima=_preco(linha, 83, 95),
        medio=_preco(linha, 96, 108),
        fechamento=_preco(linha, 109, 121),
        melhor_compra=_preco(linha, 122, 134),
        melhor_venda=_preco(linha, 135, 147),
        numero_negocios=int(_campo(linha, 148, 152) or 0),
        quantidade_negociada=int(_campo(linha, 153, 170) or 0),
        volume_negociado=_preco(linha, 171, 188),
        fator_cotacao=int(_campo(linha, 211, 217) or 1),
        codigo_isin=_campo(linha, 231, 242),
    )


def ler_arquivo_txt(caminho: str | Path) -> Iterator[RegistroCotacao]:
    with open(caminho, encoding=ENCODING) as arquivo:
        for linha in arquivo:
            registro = parsear_linha(linha.rstrip("\n").rstrip("\r"))
            if registro is not None:
                yield registro


def ler_arquivo_zip(caminho_zip: str | Path) -> Iterator[RegistroCotacao]:
    with zipfile.ZipFile(caminho_zip) as zf:
        nomes_txt = [n for n in zf.namelist() if n.upper().endswith(".TXT")]
        if not nomes_txt:
            raise ValueError(f"Nenhum .TXT encontrado dentro de {caminho_zip}")

        with zf.open(nomes_txt[0]) as bruto:
            for linha_bytes in bruto:
                linha = linha_bytes.decode(ENCODING).rstrip("\n").rstrip("\r")
                registro = parsear_linha(linha)
                if registro is not None:
                    yield registro


def filtrar_mercado_vista(
    registros: Iterator[RegistroCotacao],
) -> Iterator[RegistroCotacao]:
    """Mantém só ações/FIIs negociados no mercado à vista (010) e
    fracionário (020) — o recorte que bate com o schema atual
    (tabela cotacoes, sem contratos futuros/opções/termo)."""
    for registro in registros:
        if registro.tipo_mercado in MERCADOS_VISTA:
            yield registro


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Lê um COTAHIST .ZIP e mostra uma amostra dos registros de mercado à vista"
    )
    parser.add_argument("arquivo_zip", type=str, help="caminho do COTAHIST_A{ano}.ZIP")
    parser.add_argument("--limite", type=int, default=5, help="quantos registros mostrar")
    args = parser.parse_args()

    total = 0
    for i, registro in enumerate(filtrar_mercado_vista(ler_arquivo_zip(args.arquivo_zip))):
        if i < args.limite:
            print(registro)
        total += 1

    print(f"\nTotal de registros de mercado à vista/fracionário: {total}")