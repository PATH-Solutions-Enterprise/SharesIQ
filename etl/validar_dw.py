"""
etl/validar_dw.py

Módulo de Validação Pós-Carga e Auditoria de Qualidade do Data Warehouse (Etapa 2).

Verifica automaticamente no PostgreSQL:
  1. Existência física das 4 dimensões e 4 tabelas fato no schema dw.
  2. Paridade de volumetria entre a camada operacional (public) e dimensional (dw).
  3. Unicidade de grão (ausência de duplicidades nas chaves naturais das tabelas fato).
  4. Consistência de domínio (ausência de preços negativos/nulos inválidos e expurgo de BDRs).
  5. Integridade referencial e cobertura multi-fonte (interseção B3 x CVM x BCB).

Uso:
    python -m etl.validar_dw
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from database.conexao import conectar

TABELAS_ESPERADAS_DW = [
    "dim_data",
    "dim_setor",
    "dim_empresa",
    "dim_ativo",
    "fact_mercado",
    "fact_fundamentos",
    "fact_macro",
    "fact_dividendos",
]


def _registrar_checagem(
    lista: list[dict[str, object]],
    codigo: str,
    descricao: str,
    aprovado: bool,
    detalhe: str,
) -> None:
    lista.append({
        "codigo": codigo,
        "descricao": descricao,
        "status": "OK" if aprovado else "FALHA",
        "aprovado": bool(aprovado),
        "detalhe": detalhe,
    })


def executar_validacao_dw(
    salvar_relatorio: bool = True,
    pasta_saida: Path = Path("./data/processed"),
) -> dict[str, object]:
    """Executa todas as verificações de integridade e qualidade no PostgreSQL (public e dw)."""
    checagens: list[dict[str, object]] = []
    metricas: dict[str, object] = {}

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            # 1. Existência das tabelas no schema dw
            cursor.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'dw'
            """)
            tabelas_encontradas = {linha[0] for linha in cursor.fetchall()}
            faltantes = [t for t in TABELAS_ESPERADAS_DW if t not in tabelas_encontradas]
            _registrar_checagem(
                checagens,
                "DW-01",
                "Estrutura física do Esquema Estrela (4 dimensões e 4 tabelas fato)",
                len(faltantes) == 0,
                f"{len(tabelas_encontradas)}/8 tabelas presentes"
                if not faltantes
                else f"Tabelas ausentes: {', '.join(faltantes)}",
            )

            if faltantes:
                return {
                    "validado_em": datetime.datetime.now().isoformat(),
                    "aprovado": False,
                    "total_checagens": len(checagens),
                    "total_aprovadas": 0,
                    "checagens": checagens,
                    "metricas": metricas,
                }

            # 2. Volumetria e paridade public vs dw
            cursor.execute("""
                SELECT
                    (SELECT COUNT(*) FROM public.empresas),
                    (SELECT COUNT(*) FROM dw.dim_empresa),
                    (SELECT COUNT(*) FROM public.ativos),
                    (SELECT COUNT(*) FROM dw.dim_ativo),
                    (SELECT COUNT(*) FROM dw.dim_setor),
                    (SELECT COUNT(*) FROM dw.dim_data),
                    (SELECT COUNT(*) FROM public.cotacoes),
                    (SELECT COUNT(*) FROM dw.fact_mercado),
                    (SELECT COUNT(*) FROM public.fundamentos),
                    (SELECT COUNT(*) FROM dw.fact_fundamentos),
                    (SELECT COUNT(*) FROM public.indicadores_macro),
                    (SELECT COUNT(*) FROM dw.fact_macro)
            """)
            (
                pub_emp,
                dw_emp,
                pub_atv,
                dw_atv,
                dw_set,
                dw_dt,
                pub_cot,
                dw_merc,
                pub_fund,
                dw_fund,
                pub_mac,
                dw_mac,
            ) = cursor.fetchone()

            metricas.update({
                "dim_empresa": dw_emp,
                "dim_ativo": dw_atv,
                "dim_setor": dw_set,
                "dim_data": dw_dt,
                "fact_mercado": dw_merc,
                "fact_fundamentos": dw_fund,
                "fact_macro": dw_mac,
            })

            _registrar_checagem(
                checagens,
                "DW-02",
                "Paridade de carga B3 (public.cotacoes == dw.fact_mercado)",
                pub_cot == dw_merc and dw_merc > 0,
                f"public.cotacoes={pub_cot:,} | dw.fact_mercado={dw_merc:,}",
            )
            _registrar_checagem(
                checagens,
                "DW-03",
                "Paridade de carga CVM (public.fundamentos == dw.fact_fundamentos)",
                pub_fund == dw_fund and dw_fund > 0,
                f"public.fundamentos={pub_fund:,} | dw.fact_fundamentos={dw_fund:,}",
            )
            _registrar_checagem(
                checagens,
                "DW-04",
                "Paridade de carga BCB (public.indicadores_macro == dw.fact_macro)",
                pub_mac == dw_mac and dw_mac > 0,
                f"public.indicadores_macro={pub_mac:,} | dw.fact_macro={dw_mac:,}",
            )
            _registrar_checagem(
                checagens,
                "DW-05",
                "Paridade de dimensões cadastrais (empresas e ativos)",
                pub_emp == dw_emp and pub_atv == dw_atv and dw_atv > 0,
                f"empresas={dw_emp:,} | ativos={dw_atv:,} | setores={dw_set:,} | datas={dw_dt:,}",
            )

            # 3. Ausência de duplicidades no grão das tabelas fato
            cursor.execute("""
                SELECT
                    (SELECT COUNT(*) FROM (
                        SELECT ativo_id, data_id FROM dw.fact_mercado
                        GROUP BY ativo_id, data_id HAVING COUNT(*) > 1
                    ) t1),
                    (SELECT COUNT(*) FROM (
                        SELECT empresa_id, data_id FROM dw.fact_fundamentos
                        GROUP BY empresa_id, data_id HAVING COUNT(*) > 1
                    ) t2),
                    (SELECT COUNT(*) FROM (
                        SELECT data_id FROM dw.fact_macro
                        GROUP BY data_id HAVING COUNT(*) > 1
                    ) t3)
            """)
            dup_merc, dup_fund, dup_mac = cursor.fetchone()
            _registrar_checagem(
                checagens,
                "DW-06",
                "Unicidade de grão (zero duplicidades em fact_mercado, fact_fundamentos e fact_macro)",
                (dup_merc + dup_fund + dup_mac) == 0,
                f"duplicatas: mercado={dup_merc}, fundamentos={dup_fund}, macro={dup_mac}",
            )

            # 4. Consistência de preços, preenchimento de preco_medio/titulos e expurgo de BDRs
            cursor.execute("""
                SELECT
                    COUNT(*) FILTER (
                        WHERE preco_fechamento IS NULL OR preco_fechamento <= 0
                           OR preco_abertura < 0 OR preco_maximo < 0 OR preco_minimo < 0
                    ),
                    COUNT(*) FILTER (
                        WHERE preco_medio IS NULL OR quantidade_titulos_negociados IS NULL
                    )
                FROM dw.fact_mercado
            """)
            precos_invalidos, campos_nulos_mercado = cursor.fetchone()
            _registrar_checagem(
                checagens,
                "DW-07",
                "Domínio de preços OHLCV e preenchimento de preço médio / títulos negociados",
                precos_invalidos == 0 and campos_nulos_mercado == 0,
                f"precos_invalidos={precos_invalidos} | nulos_medio_ou_titulos={campos_nulos_mercado}",
            )

            cursor.execute("""
                SELECT COUNT(*)
                FROM dw.dim_ativo
                WHERE ticker ~ '(32|33|34|35|39)$'
            """)
            bdrs_restantes = cursor.fetchone()[0]
            _registrar_checagem(
                checagens,
                "DW-08",
                "Pureza do universo de ações brasileiras (ausência de BDRs estrangeiros)",
                bdrs_restantes == 0,
                f"BDRs estrangeiros encontrados em dw.dim_ativo={bdrs_restantes}",
            )

            # 5. Integração multi-fonte (B3 x CVM x BCB)
            cursor.execute("""
                SELECT
                    COUNT(DISTINCT fm.empresa_id),
                    COUNT(DISTINCT fm.ativo_id),
                    MIN(dd.data_completa),
                    MAX(dd.data_completa)
                FROM dw.fact_mercado fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE EXISTS (
                    SELECT 1 FROM dw.fact_fundamentos ff WHERE ff.empresa_id = fm.empresa_id
                )
                AND EXISTS (
                    SELECT 1 FROM dw.fact_macro fmac WHERE fmac.data_id = fm.data_id
                )
            """)
            emp_3_bases, atv_3_bases, dt_min, dt_max = cursor.fetchone()
            metricas.update({
                "empresas_integradas_3_bases": emp_3_bases,
                "ativos_integrados_3_bases": atv_3_bases,
                "janela_mercado_inicio": dt_min.isoformat() if dt_min else None,
                "janela_mercado_fim": dt_max.isoformat() if dt_max else None,
            })
            _registrar_checagem(
                checagens,
                "DW-09",
                "Integração multi-fonte (empresas com fatos simultâneos em B3 + CVM + BCB)",
                emp_3_bases >= 300,
                f"{emp_3_bases} empresas ({atv_3_bases} tickers) integradas nas 3 bases ({dt_min} a {dt_max})",
            )

    finally:
        conexao.close()

    total_ok = sum(1 for c in checagens if c["aprovado"])
    aprovado_geral = total_ok == len(checagens)

    relatorio = {
        "validado_em": datetime.datetime.now().isoformat(),
        "aprovado": aprovado_geral,
        "total_checagens": len(checagens),
        "total_aprovadas": total_ok,
        "checagens": checagens,
        "metricas_dw": metricas,
    }

    if salvar_relatorio:
        pasta_saida.mkdir(parents=True, exist_ok=True)
        caminho_json = pasta_saida / "relatorio_validacao_dw.json"
        caminho_json.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return relatorio


def imprimir_relatorio_validacao(relatorio: dict[str, object]) -> None:
    print("\n" + "=" * 76)
    print("LAUDO DE VALIDAÇÃO PÓS-CARGA DO DATA WAREHOUSE")
    print("=" * 76)
    for item in relatorio.get("checagens", []):
        tag = "[OK]   " if item["aprovado"] else "[FALHA]"
        print(f"  {tag} {item['codigo']} — {item['descricao']}")
        print(f"           └─ {item['detalhe']}")
    print("-" * 76)
    status_txt = "APROVADO (100%)" if relatorio["aprovado"] else "REPROVADO"
    print(
        f"Resultado Final: {status_txt} "
        f"({relatorio['total_aprovadas']}/{relatorio['total_checagens']} verificações aprovadas)"
    )
    print("=" * 76)


def main():
    relatorio = executar_validacao_dw(salvar_relatorio=True)
    imprimir_relatorio_validacao(relatorio)
    if not relatorio["aprovado"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
