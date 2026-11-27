"""
etl/processar_cvm.py

Responsabilidade:
  1. Ler o arquivo de cadastro (data/raw/cad_cia_aberta.csv) e os pacotes anuais
     DFP da CVM (data/raw/dfp_cia_aberta_{ano}.zip). Caso ainda não existam em
     data/raw/, aciona a coleta automática via etl/coletar_cvm.py.
  2. Salvar os arquivos CSV tratados em data/processed/:
       - data/processed/empresas_cvm.csv
       - data/processed/fundamentos_DFP_{ano}.csv
       - data/processed/fundamentos_cvm.csv (consolidado histórico)
  3. Carregar em lote as empresas e os fundamentos nas tabelas SQL operacionais
     (public.empresas e public.fundamentos) e sincronizar o Data Warehouse
     dimensional (dw.dim_setor, dw.dim_empresa, dw.dim_data e dw.fact_fundamentos).

Uso (a partir da raiz do projeto):
    python -m etl.processar_cvm
    python -m etl.processar_cvm --anos 10
    python -m etl.processar_cvm --apenas-csv
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import astuple, fields
import datetime
import json
from pathlib import Path

from etl.coletar_cvm import baixar_cadastro_cvm, baixar_dfp_ano
from etl.parser_cvm import (
    RegistroEmpresaCVM,
    RegistroFundamentoCVM,
    ler_arquivo_dfp_zip,
    ler_cadastro_cvm,
)
from repositories.dw_repository import (
    garantir_schema_dw,
    obter_resumo_dw,
    sincronizar_dw_incremental,
)
from repositories.empresa_repository import (
    inserir_empresas_cvm_em_lote,
    obter_mapa_empresas_por_cnpj,
)
from repositories.fundamento_repository import (
    inserir_fundamentos_em_lote,
    obter_resumo_fundamentos,
)

COLUNAS_FUNDAMENTOS = [campo.name for campo in fields(RegistroFundamentoCVM)]
COLUNAS_EMPRESAS = [campo.name for campo in fields(RegistroEmpresaCVM)]
TAMANHO_LOTE_SQL = 1000


def processar_cadastro_csv(
    caminho_raw_cad: Path,
    pasta_saida: Path,
) -> list[RegistroEmpresaCVM]:
    """Lê cad_cia_aberta.csv e grava data/processed/empresas_cvm.csv."""
    empresas = ler_cadastro_cvm(caminho_raw_cad)
    if not empresas:
        return []

    pasta_saida.mkdir(parents=True, exist_ok=True)
    caminho_csv = pasta_saida / "empresas_cvm.csv"
    tmp_csv = caminho_csv.with_suffix(".csv.part")

    with open(tmp_csv, mode="w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
        escritor.writerow(COLUNAS_EMPRESAS)
        for emp in empresas:
            escritor.writerow(astuple(emp))

    tmp_csv.replace(caminho_csv)
    tamanho_kb = caminho_csv.stat().st_size / 1024
    print(f"[CVM -> PROCESSED] {caminho_csv.name}: {len(empresas)} empresas salvas ({tamanho_kb:.1f} KB)")
    return empresas


def processar_arquivo_dfp_zip(
    caminho_zip: Path,
    pasta_saida: Path,
    forcar: bool = False,
) -> list[RegistroFundamentoCVM]:
    """Processa um arquivo dfp_cia_aberta_{ano}.zip, grava o CSV anual correspondente
    em data/processed/ e retorna a lista de RegistroFundamentoCVM extraídos."""
    pasta_saida.mkdir(parents=True, exist_ok=True)
    sufixo_ano = caminho_zip.stem.split("_")[-1]
    caminho_csv = pasta_saida / f"fundamentos_DFP_{sufixo_ano}.csv"

    registros = list(ler_arquivo_dfp_zip(caminho_zip))

    if not caminho_csv.exists() or forcar:
        tmp_csv = caminho_csv.with_suffix(".csv.part")
        with open(tmp_csv, mode="w", encoding="utf-8-sig", newline="") as f:
            escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
            escritor.writerow(COLUNAS_FUNDAMENTOS)
            for reg in registros:
                escritor.writerow(astuple(reg))
        tmp_csv.replace(caminho_csv)
        tamanho_kb = caminho_csv.stat().st_size / 1024
        print(
            f"[CVM -> PROCESSED] {caminho_csv.name}: {len(registros)} demonstrações salvas ({tamanho_kb:.1f} KB)"
        )
    else:
        print(f"[skip] {caminho_csv.name} já existe ({len(registros)} demonstrações lidas)")

    return registros


def salvar_csv_consolidado_fundamentos(
    todos_registros: list[RegistroFundamentoCVM],
    pasta_saida: Path,
) -> Path | None:
    """Grava o arquivo unificado data/processed/fundamentos_cvm.csv contendo todo o histórico."""
    if not todos_registros:
        return None

    pasta_saida.mkdir(parents=True, exist_ok=True)
    caminho_csv = pasta_saida / "fundamentos_cvm.csv"
    tmp_csv = caminho_csv.with_suffix(".csv.part")

    # Deduplica por (cnpj, data_referencia) mantendo o registro mais recente (de arquivo de ano posterior)
    por_chave: dict[tuple[str, datetime.date], RegistroFundamentoCVM] = {}
    for reg in todos_registros:
        por_chave[(reg.cnpj, reg.data_referencia)] = reg

    ordenados = sorted(por_chave.values(), key=lambda r: (r.data_referencia, r.cnpj))
    with open(tmp_csv, mode="w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
        escritor.writerow(COLUNAS_FUNDAMENTOS)
        for reg in ordenados:
            escritor.writerow(astuple(reg))

    tmp_csv.replace(caminho_csv)
    tamanho_mb = caminho_csv.stat().st_size / 1_048_576
    print(
        f"[CVM -> PROCESSED] {caminho_csv.name}: {len(ordenados)} fundamentos consolidados ({tamanho_mb:.2f} MB)"
    )
    return caminho_csv


def carregar_cvm_no_banco(
    empresas_cad: list[RegistroEmpresaCVM],
    fundamentos: list[RegistroFundamentoCVM],
    sincronizar_dw: bool = True,
) -> dict[str, object]:
    """Insere em lote o cadastro de empresas e as demonstrações financeiras da CVM
    em public.empresas, public.fundamentos e sincroniza o Data Warehouse (schema dw)."""
    por_cnpj_empresa: dict[str, tuple[str, str, str, str, str]] = {}

    for emp in empresas_cad:
        por_cnpj_empresa[emp.cnpj] = (
            emp.nome_razao_social[:150],
            emp.cnpj[:18],
            emp.setor[:100],
            emp.setor[:100],
            "Companhia Aberta CVM",
        )

    # Garante também empresas que aparecem nos arquivos DFP mas não estavam no cad_cia_aberta.csv
    for fund in fundamentos:
        if fund.cnpj not in por_cnpj_empresa and fund.nome_empresa:
            por_cnpj_empresa[fund.cnpj] = (
                fund.nome_empresa[:150],
                fund.cnpj[:18],
                "Não Classificado",
                "Não Classificado",
                "Companhia Aberta CVM",
            )

    lista_empresas_tuplas = list(por_cnpj_empresa.values())
    total_empresas_upsert = 0
    for i in range(0, len(lista_empresas_tuplas), TAMANHO_LOTE_SQL):
        fatia = lista_empresas_tuplas[i : i + TAMANHO_LOTE_SQL]
        total_empresas_upsert += inserir_empresas_cvm_em_lote(fatia)

    print(f"[CVM -> PUBLIC] {total_empresas_upsert} empresas cadastradas/atualizadas em public.empresas.")

    mapa_cnpj_id = obter_mapa_empresas_por_cnpj()

    # Deduplica fundamentos por (empresa_id, data_referencia) antes do envio em lote
    fundamentos_unicos: dict[tuple[int, datetime.date], tuple] = {}
    for fund in fundamentos:
        emp_id = mapa_cnpj_id.get(fund.cnpj)
        if emp_id is None:
            continue
        fundamentos_unicos[(emp_id, fund.data_referencia)] = (
            emp_id,
            fund.data_referencia,
            fund.receita,
            fund.lucro_liquido,
            fund.ebit,
            fund.ebitda,
            fund.ativo_total,
            fund.passivo_total,
            fund.patrimonio_liquido,
            fund.divida_bruta,
            fund.caixa,
        )

    tuplas_fundamentos = list(fundamentos_unicos.values())
    total_fundamentos_upsert = 0
    for i in range(0, len(tuplas_fundamentos), TAMANHO_LOTE_SQL):
        fatia = tuplas_fundamentos[i : i + TAMANHO_LOTE_SQL]
        total_fundamentos_upsert += inserir_fundamentos_em_lote(fatia)

    print(
        f"[CVM -> PUBLIC] {total_fundamentos_upsert} demonstrações gravadas/atualizadas em public.fundamentos."
    )

    resumo_dw = None
    if sincronizar_dw:
        garantir_schema_dw()
        sincronizar_dw_incremental()
        resumo_dw = obter_resumo_dw()
        print(
            f"[CVM -> DW] Sincronização concluída: {resumo_dw['total_empresas']} empresas em dw.dim_empresa "
            f"e {resumo_dw['total_fatos_fundamentos']} registros em dw.fact_fundamentos."
        )

    resumo_pub = obter_resumo_fundamentos()
    return {
        "empresas_processadas": total_empresas_upsert,
        "fundamentos_processados": total_fundamentos_upsert,
        "schema_public_fundamentos": resumo_pub,
        "schema_dw": resumo_dw,
    }


def integralizar_base_cvm(
    pasta_raw: Path = Path("./data/raw"),
    pasta_processed: Path = Path("./data/processed"),
    anos: int = 10,
    forcar_download: bool = False,
    forcar_reprocessamento: bool = False,
    carregar_banco: bool = True,
    sincronizar_dw: bool = True,
) -> dict[str, object]:
    """Orquestra a coleta (se necessário), o processamento para CSV em data/processed/
    e a carga nas tabelas SQL (public + dw) dos dados da CVM."""
    caminho_cad = pasta_raw / "cad_cia_aberta.csv"
    if not caminho_cad.exists() or forcar_download:
        baixar_cadastro_cvm(pasta_raw, forcar=forcar_download)

    arquivos_zip = sorted(pasta_raw.glob("dfp_cia_aberta_*.zip"))
    if not arquivos_zip or forcar_download:
        ano_atual = datetime.date.today().year
        for ano in range(ano_atual - anos, ano_atual + 1):
            baixar_dfp_ano(ano, pasta_raw, forcar=forcar_download)
        arquivos_zip = sorted(pasta_raw.glob("dfp_cia_aberta_*.zip"))

    empresas_cad = processar_cadastro_csv(caminho_cad, pasta_processed) if caminho_cad.exists() else []

    todos_fundamentos: list[RegistroFundamentoCVM] = []
    for caminho_zip in arquivos_zip:
        registros_ano = processar_arquivo_dfp_zip(
            caminho_zip,
            pasta_processed,
            forcar=forcar_reprocessamento,
        )
        todos_fundamentos.extend(registros_ano)

    salvar_csv_consolidado_fundamentos(todos_fundamentos, pasta_processed)

    if carregar_banco and (empresas_cad or todos_fundamentos):
        return carregar_cvm_no_banco(empresas_cad, todos_fundamentos, sincronizar_dw=sincronizar_dw)

    return {
        "empresas_processadas_csv": len(empresas_cad),
        "fundamentos_processados_csv": len(todos_fundamentos),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Coleta, processa os arquivos DFP/Cadastro da CVM para data/processed e carrega no SQL/DW"
    )
    parser.add_argument(
        "--origem",
        type=str,
        default="./data/raw",
        help="pasta contendo cad_cia_aberta.csv e dfp_cia_aberta_*.zip (padrão: ./data/raw)",
    )
    parser.add_argument(
        "--saida",
        type=str,
        default="./data/processed",
        help="pasta onde salvar os CSVs tratados (padrão: ./data/processed)",
    )
    parser.add_argument(
        "--anos",
        type=int,
        default=10,
        help="quantidade de anos históricos a coletar caso ainda não existam em data/raw (padrão: 10)",
    )
    parser.add_argument(
        "--forcar",
        action="store_true",
        help="força o reprocessamento dos CSVs em data/processed",
    )
    parser.add_argument(
        "--apenas-csv",
        action="store_true",
        help="gera apenas os arquivos CSV em data/processed sem gravar no PostgreSQL",
    )
    args = parser.parse_args()

    resultado = integralizar_base_cvm(
        pasta_raw=Path(args.origem),
        pasta_processed=Path(args.saida),
        anos=args.anos,
        forcar_reprocessamento=args.forcar,
        carregar_banco=not args.apenas_csv,
    )

    print("\n=== Resumo do Processamento e Integralização CVM ===")
    print(json.dumps(resultado, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
