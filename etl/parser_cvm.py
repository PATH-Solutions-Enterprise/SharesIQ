"""
etl/parser_cvm.py

Responsabilidade única: ler os arquivos brutos da CVM (cad_cia_aberta.csv e
dfp_cia_aberta_{ano}.zip) em data/raw/ e transformá-los em objetos tipados:
  - RegistroEmpresaCVM (cadastro institucional com CNPJ e setor)
  - RegistroFundamentoCVM (indicadores de DRE, Balanço Patrimonial e DFC consolidados por empresa e data)

Layout oficial CVM:
  https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/META/meta_dfp_cia_aberta.txt
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import io
from pathlib import Path
from typing import Iterator
import zipfile

ENCODING_CVM = "latin-1"


@dataclass
class RegistroEmpresaCVM:
    cnpj: str
    nome_razao_social: str
    nome_pregao: str
    setor: str
    situacao: str
    codigo_cvm: str


@dataclass
class RegistroFundamentoCVM:
    cnpj: str
    nome_empresa: str
    codigo_cvm: str
    data_referencia: date
    receita: Decimal | None = None
    lucro_liquido: Decimal | None = None
    ebit: Decimal | None = None
    ebitda: Decimal | None = None
    ativo_total: Decimal | None = None
    passivo_total: Decimal | None = None
    patrimonio_liquido: Decimal | None = None
    divida_bruta: Decimal | None = None
    caixa: Decimal | None = None


def _parsear_valor_cvm(valor_str: str | None, escala_moeda: str | None) -> Decimal | None:
    if not valor_str:
        return None
    texto = valor_str.strip().replace(",", ".")
    if not texto:
        return None
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None

    escala = (escala_moeda or "").strip().upper()
    if escala.startswith("MIL"):
        valor = valor * Decimal("1000")
    return valor.quantize(Decimal("0.01"))


def _parsear_data_cvm(data_str: str | None) -> date | None:
    if not data_str:
        return None
    texto = data_str.strip()
    if len(texto) < 10:
        return None
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def ler_cadastro_cvm(caminho_csv: str | Path) -> list[RegistroEmpresaCVM]:
    """Lê o arquivo cad_cia_aberta.csv da CVM e retorna uma lista deduplicada por CNPJ
    (priorizando registros com SIT == 'ATIVO')."""
    caminho = Path(caminho_csv)
    if not caminho.exists():
        return []

    por_cnpj: dict[str, RegistroEmpresaCVM] = {}

    with open(caminho, mode="r", encoding=ENCODING_CVM, newline="") as f:
        leitor = csv.DictReader(f, delimiter=";")
        for linha in leitor:
            cnpj = (linha.get("CNPJ_CIA") or "").strip()
            razao = (linha.get("DENOM_SOCIAL") or "").strip()
            if not cnpj or not razao:
                continue

            pregao = (linha.get("DENOM_COMERC") or razao).strip() or razao
            setor = (linha.get("SETOR_ATIV") or "Não Classificado").strip() or "Não Classificado"
            situacao = (linha.get("SIT") or "").strip().upper()
            cod_cvm = (linha.get("CD_CVM") or "").strip()

            novo = RegistroEmpresaCVM(
                cnpj=cnpj,
                nome_razao_social=razao[:150],
                nome_pregao=pregao[:100],
                setor=setor[:100],
                situacao=situacao,
                codigo_cvm=cod_cvm,
            )

            existente = por_cnpj.get(cnpj)
            if existente is None or (situacao == "ATIVO" and existente.situacao != "ATIVO"):
                por_cnpj[cnpj] = novo

    return list(por_cnpj.values())


def _processar_demonstrativo_csv(
    zf: zipfile.ZipFile,
    nome_interno: str,
    tipo_dem: str,
    acumulador: dict[tuple[str, date], dict[str, object]],
    chaves_bloqueadas: set[tuple[str, date]] | None = None,
) -> set[tuple[str, date]]:
    """Lê um único CSV interno de um ZIP de DFP (DRE, BPA, BPP ou DFC_MI) e acumula as contas."""
    chaves_tocadas: set[tuple[str, date]] = set()

    with zf.open(nome_interno) as bruto:
        texto = io.TextIOWrapper(bruto, encoding=ENCODING_CVM, errors="replace", newline="")
        leitor = csv.DictReader(texto, delimiter=";")

        for linha in leitor:
            ordem = (linha.get("ORDEM_EXERC") or "").strip().upper()
            if not ordem.endswith("LTIMO") or ordem.startswith("PEN"):
                # Mantém apenas 'ÚLTIMO' (ignora 'PENÚLTIMO' / 'ANTEPENÚLTIMO')
                continue

            cnpj = (linha.get("CNPJ_CIA") or "").strip()
            dt_ref = _parsear_data_cvm(linha.get("DT_REFER"))
            if not cnpj or dt_ref is None:
                continue

            chave = (cnpj, dt_ref)
            if chaves_bloqueadas and chave in chaves_bloqueadas:
                continue

            valor = _parsear_valor_cvm(linha.get("VL_CONTA"), linha.get("ESCALA_MOEDA"))
            if valor is None:
                continue

            cd_conta = (linha.get("CD_CONTA") or "").strip()
            ds_conta = (linha.get("DS_CONTA") or "").strip().lower()

            reg = acumulador.get(chave)
            if reg is None:
                reg = {
                    "cnpj": cnpj,
                    "nome_empresa": (linha.get("DENOM_CIA") or "").strip()[:150],
                    "codigo_cvm": (linha.get("CD_CVM") or "").strip(),
                    "data_referencia": dt_ref,
                    "receita": None,
                    "lucro_liquido": None,
                    "lucro_fallback": None,
                    "ebit": None,
                    "depreciacao": Decimal("0.00"),
                    "tem_depreciacao": False,
                    "ativo_total": None,
                    "passivo_circ": Decimal("0.00"),
                    "passivo_nao_circ": Decimal("0.00"),
                    "tem_passivo_parcial": False,
                    "passivo_Mais_pl": None,
                    "patrimonio_liquido": None,
                    "divida_cp": Decimal("0.00"),
                    "divida_lp": Decimal("0.00"),
                    "tem_divida": False,
                    "caixa_eq": Decimal("0.00"),
                    "aplic_fin": Decimal("0.00"),
                    "tem_caixa": False,
                }
                acumulador[chave] = reg

            chaves_tocadas.add(chave)

            if tipo_dem == "DRE":
                if cd_conta == "3.01":
                    reg["receita"] = valor
                elif cd_conta == "3.05":
                    reg["ebit"] = valor
                elif cd_conta == "3.11":
                    reg["lucro_liquido"] = valor
                elif cd_conta in ("3.09", "3.13") and reg["lucro_fallback"] is None:
                    reg["lucro_fallback"] = valor

            elif tipo_dem == "BPA":
                if cd_conta == "1":
                    reg["ativo_total"] = valor
                elif cd_conta == "1.01.01":
                    reg["caixa_eq"] = valor
                    reg["tem_caixa"] = True
                elif cd_conta == "1.01.02":
                    reg["aplic_fin"] = valor
                    reg["tem_caixa"] = True

            elif tipo_dem == "BPP":
                if cd_conta == "2":
                    reg["passivo_Mais_pl"] = valor
                elif cd_conta == "2.01":
                    reg["passivo_circ"] = valor
                    reg["tem_passivo_parcial"] = True
                elif cd_conta == "2.02":
                    reg["passivo_nao_circ"] = valor
                    reg["tem_passivo_parcial"] = True
                elif cd_conta == "2.03" or (
                    cd_conta in ("2.05", "2.07") and "patrim" in ds_conta and reg["patrimonio_liquido"] is None
                ):
                    reg["patrimonio_liquido"] = valor
                elif cd_conta == "2.01.04":
                    reg["divida_cp"] = valor
                    reg["tem_divida"] = True
                elif cd_conta == "2.02.01":
                    reg["divida_lp"] = valor
                    reg["tem_divida"] = True

            elif tipo_dem == "DFC_MI":
                if cd_conta.startswith("6.01.01.") and (
                    "deprecia" in ds_conta or "amortiza" in ds_conta or "exaust" in ds_conta
                ):
                    reg["depreciacao"] = Decimal(str(reg["depreciacao"])) + abs(valor)
                    reg["tem_depreciacao"] = True

    return chaves_tocadas


def _localizar_csv_no_zip(nomes_zip: list[str], sufixo_busca: str) -> str | None:
    sufixo_upper = sufixo_busca.upper()
    for nome in nomes_zip:
        if sufixo_upper in nome.upper() and nome.upper().endswith(".CSV"):
            return nome
    return None


def ler_arquivo_dfp_zip(caminho_zip: str | Path) -> Iterator[RegistroFundamentoCVM]:
    """Lê um arquivo dfp_cia_aberta_{ano}.zip, priorizando demonstrações consolidadas (_con_)
    e usando individuais (_ind_) como fallback para companhias sem consolidado."""
    acumulador: dict[tuple[str, date], dict[str, object]] = {}

    with zipfile.ZipFile(caminho_zip) as zf:
        nomes = zf.namelist()

        for tipo_dem in ("DRE", "BPA", "BPP", "DFC_MI"):
            csv_con = _localizar_csv_no_zip(nomes, f"_{tipo_dem}_con_")
            chaves_con: set[tuple[str, date]] = set()
            if csv_con:
                chaves_con = _processar_demonstrativo_csv(zf, csv_con, tipo_dem, acumulador)

            csv_ind = _localizar_csv_no_zip(nomes, f"_{tipo_dem}_ind_")
            if csv_ind:
                _processar_demonstrativo_csv(
                    zf,
                    csv_ind,
                    tipo_dem,
                    acumulador,
                    chaves_bloqueadas=chaves_con,
                )

    for chave in sorted(acumulador.keys(), key=lambda x: (x[1], x[0])):
        d = acumulador[chave]

        lucro = d["lucro_liquido"] if d["lucro_liquido"] is not None else d["lucro_fallback"]
        ebit = d["ebit"]
        ebitda = None
        if ebit is not None and d["tem_depreciacao"]:
            ebitda = (Decimal(str(ebit)) + Decimal(str(d["depreciacao"]))).quantize(Decimal("0.01"))
        elif ebit is not None:
            ebitda = ebit

        pl = d["patrimonio_liquido"]
        passivo_total = None
        if d["tem_passivo_parcial"]:
            passivo_total = (Decimal(str(d["passivo_circ"])) + Decimal(str(d["passivo_nao_circ"]))).quantize(
                Decimal("0.01")
            )
        elif d["passivo_Mais_pl"] is not None and pl is not None:
            passivo_total = (Decimal(str(d["passivo_Mais_pl"])) - Decimal(str(pl))).quantize(Decimal("0.01"))

        divida_bruta = None
        if d["tem_divida"]:
            divida_bruta = (Decimal(str(d["divida_cp"])) + Decimal(str(d["divida_lp"]))).quantize(Decimal("0.01"))

        caixa = None
        if d["tem_caixa"]:
            caixa = (Decimal(str(d["caixa_eq"])) + Decimal(str(d["aplic_fin"]))).quantize(Decimal("0.01"))

        yield RegistroFundamentoCVM(
            cnpj=str(d["cnpj"]),
            nome_empresa=str(d["nome_empresa"]),
            codigo_cvm=str(d["codigo_cvm"]),
            data_referencia=d["data_referencia"],
            receita=d["receita"],
            lucro_liquido=lucro,
            ebit=ebit,
            ebitda=ebitda,
            ativo_total=d["ativo_total"],
            passivo_total=passivo_total,
            patrimonio_liquido=pl,
            divida_bruta=divida_bruta,
            caixa=caixa,
        )
