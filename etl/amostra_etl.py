"""
etl/amostra_etl.py

Pipeline de ETL de Amostra Isolada (Sandbox Dimensional: schema `dw_amostra`).

Projetado especialmente para demonstração ao vivo em banca/apresentação:
  - NÃO altera absolutamente nada nos schemas principais (`public` e `dw`).
  - Extrai e processa ao vivo os arquivos BRUTOS de um único ano (padrão: 2025):
      1. B3  : data/raw/COTAHIST_A{ano}.ZIP (baixa se não existir, faz parse de 245 bytes)
      2. CVM : data/raw/cad_cia_aberta.csv + dfp_cia_aberta_{ano}.zip (parse contábil MIL -> R$)
      3. BCB : requisição ao vivo na API SGS do Banco Central para o ano escolhido
               (com fallback automático p/ cache caso esteja sem Wi-Fi na sala)
  - Salva os CSVs transformados da amostra em data/processed/amostra/
  - Recria do zero e carrega o Modelo Estrela espelho `dw_amostra.*` no PostgreSQL,
    permitindo consultar `SELECT * FROM dw_amostra.fact_mercado` direto no pgAdmin!

Comandos para a apresentação:
    python -m etl.amostra_etl --limpar            # Zera dw_amostra p/ mostrar vazio no pgAdmin
    python -m etl.amostra_etl --ano 2025          # Roda o ETL completo de 2025 em ~6-8s
    python main.py --amostra --ano 2025           # Atalho equivalente pelo main.py
"""

from __future__ import annotations

import argparse
import csv
import datetime
from decimal import Decimal
import json
from pathlib import Path
import time

from database.conexao import conectar
from etl.coletar_bcb import coletar_series_bcb
from etl.coletar_cotahist import baixar_ano, nome_arquivo
from etl.coletar_cvm import baixar_cadastro_cvm, baixar_dfp_ano, nome_arquivo_dfp
from etl.conciliador_b3_cvm import (
    MAPA_RADICAL_TICKER_CNPJ,
    _tokens_limpos,
    eh_acao_brasileira,
)
from etl.parser_cotahist import filtrar_mercado_vista, ler_arquivo_zip
from etl.parser_cvm import (
    RegistroEmpresaCVM,
    RegistroFundamentoCVM,
    ler_arquivo_dfp_zip,
    ler_cadastro_cvm,
)

SCHEMA_AMOSTRA = "dw_amostra"


def preparar_schema_amostra(apenas_vazio: bool = False) -> dict[str, int]:
    """Recria o schema isolado `dw_amostra` a partir de dw/schema_dw.sql,
    sem tocar nos schemas `public` ou `dw`."""
    caminho_ddl = Path(__file__).resolve().parent.parent / "dw" / "schema_dw.sql"
    ddl_original = caminho_ddl.read_text(encoding="utf-8")

    ddl_amostra = (
        ddl_original.replace("CREATE SCHEMA IF NOT EXISTS dw;", f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_AMOSTRA};")
        .replace("dw.", f"{SCHEMA_AMOSTRA}.")
        .replace("idx_", "idx_amostra_")
        .replace("uq_dw_", "uq_amostra_dw_")
        .replace("uq_fact_", "uq_amostra_fact_")
    )

    conexao = conectar()
    try:
        with conexao.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA_AMOSTRA} CASCADE;")
            cur.execute(ddl_amostra)
        conexao.commit()
    finally:
        conexao.close()

    if apenas_vazio:
        print(
            f"[AMOSTRA] Schema '{SCHEMA_AMOSTRA}' recriado VAZIO (0 registros em todas as 8 tabelas). "
            "Schemas 'public' e 'dw' permanecem 100% intactos."
        )
    return {"tabelas_criadas": 8}


def _obter_series_bcb_ano(
    ano: int,
    pasta_raw: Path,
    pasta_saida_amostra: Path,
) -> dict[datetime.date, dict[str, Decimal]]:
    dt_ini = datetime.date(ano, 1, 1)
    dt_fim = min(datetime.date(ano, 12, 31), datetime.date.today())

    try:
        por_data, _ = coletar_series_bcb(
            data_inicial=dt_ini,
            data_final=dt_fim,
            destino_raw=pasta_saida_amostra,
        )
        if por_data:
            return por_data
    except Exception as exc:
        print(f"[BCB Amostra] Rede indisponível ({exc}); lendo recorte {ano} do snapshot bruto...")

    caminho_cache = pasta_raw / "bcb_sgs_series.json"
    por_data_fallback: dict[datetime.date, dict[str, Decimal]] = {}
    if caminho_cache.exists():
        conteudo = json.loads(caminho_cache.read_text(encoding="utf-8"))
        for campo, itens in conteudo.get("series", {}).items():
            for item in itens:
                dt = datetime.date.fromisoformat(item["data"])
                if dt_ini <= dt <= dt_fim:
                    por_data_fallback.setdefault(dt, {})[campo] = Decimal(str(item["valor"]))
    return por_data_fallback


def _conciliar_em_memoria(
    empresas_cvm: list[RegistroEmpresaCVM],
    fundamentos_ano: list[RegistroFundamentoCVM],
) -> tuple[
    dict[int, tuple[str | None, str, str, str]],
    dict[str, int],
    callable,
]:
    """Monta índice em memória {empresa_id: (cnpj, razao, pregao, setor)} sem tocar no banco."""
    cnpjs_com_fund = {f.cnpj for f in fundamentos_ano}
    empresas_por_cnpj: dict[str, tuple[str, str, str, bool]] = {}

    for emp in empresas_cvm:
        empresas_por_cnpj[emp.cnpj] = (
            emp.nome_razao_social,
            emp.nome_pregao,
            emp.setor or "Não Classificado",
            emp.situacao == "ATIVO",
        )
    for fund in fundamentos_ano:
        if fund.cnpj not in empresas_por_cnpj:
            empresas_por_cnpj[fund.cnpj] = (
                fund.nome_empresa,
                fund.nome_empresa,
                "Não Classificado",
                True,
            )

    catalogo_emp: dict[int, tuple[str | None, str, str, str]] = {}
    cnpj_para_id: dict[str, int] = {}
    candidatos: list[tuple[int, bool, bool, str, str]] = []

    prox_id = 1
    for cnpj in sorted(empresas_por_cnpj.keys()):
        razao, pregao, setor, ativo = empresas_por_cnpj[cnpj]
        catalogo_emp[prox_id] = (cnpj, razao, pregao, setor)
        cnpj_para_id[cnpj] = prox_id
        candidatos.append((prox_id, cnpj in cnpjs_com_fund, ativo, pregao, razao))
        prox_id += 1

    candidatos.sort(key=lambda x: (x[1], x[2]))
    idx_compacto: dict[str, int] = {}
    idx_tok1: dict[str, int] = {}
    idx_tok2: dict[str, int] = {}
    lista_prefixos: list[tuple[str, int]] = []

    for emp_id, _tf, _at, pregao, razao in candidatos:
        for txt in (razao, pregao):
            toks = _tokens_limpos(txt)
            if not toks:
                continue
            unido = "".join(toks)
            idx_compacto[unido] = emp_id
            idx_compacto[unido[:12]] = emp_id
            if len(toks[0]) >= 3:
                idx_tok1[toks[0]] = emp_id
            if len(toks) >= 2:
                idx_tok2[toks[0] + toks[1]] = emp_id
            lista_prefixos.append((unido, emp_id))

    emissores_b3_extras: dict[str, int] = {}

    def resolver(ticker: str, nome_b3: str) -> int:
        nonlocal prox_id
        radical = ticker[:4].upper()
        cnpj_can = MAPA_RADICAL_TICKER_CNPJ.get(radical)
        if cnpj_can and cnpj_can in cnpj_para_id:
            return cnpj_para_id[cnpj_can]

        toks = _tokens_limpos(nome_b3)
        unido = "".join(toks)
        if unido:
            achado = idx_compacto.get(unido) or idx_compacto.get(unido[:12])
            if achado:
                return achado
            if len(toks) >= 2 and (toks[0] + toks[1]) in idx_tok2:
                return idx_tok2[toks[0] + toks[1]]
            if len(toks[0]) >= 3 and toks[0] in idx_tok1:
                return idx_tok1[toks[0]]
            if len(unido) >= 4:
                for cand_u, cand_id in reversed(lista_prefixos):
                    if cand_u.startswith(unido) or unido.startswith(cand_u):
                        return cand_id

        chave_b3 = (nome_b3 or radical).strip().upper()
        if chave_b3 not in emissores_b3_extras:
            emissores_b3_extras[chave_b3] = prox_id
            catalogo_emp[prox_id] = (None, chave_b3, chave_b3, "Mercado de Capitais B3")
            prox_id += 1
        return emissores_b3_extras[chave_b3]

    return catalogo_emp, cnpj_para_id, resolver


def executar_etl_amostra(
    ano: int = 2025,
    tickers_filtro: set[str] | None = None,
    pasta_raw: Path = Path("./data/raw"),
    pasta_saida: Path = Path("./data/processed/amostra"),
) -> dict[str, object]:
    """Executa o ETL completo (Extract -> Transform -> Load) de 1 ano bruto direto para
    o schema isolado `dw_amostra`, preservando 100% os schemas `public` e `dw`."""
    t0 = time.perf_counter()
    pasta_saida.mkdir(parents=True, exist_ok=True)

    print("=" * 82)
    print(f"SHARESIQ — ETL DE AMOSTRA AO VIVO (ANO {ano}) -> SCHEMA ISOLADO '{SCHEMA_AMOSTRA}'")
    print("Obs.: Os schemas principais 'public' e 'dw' NÃO são alterados por este processo.")
    print("=" * 82)

    # ------------------------------------------------------------------
    # 1. EXTRACT (Leitura direta dos arquivos brutos de data/raw/ e API BCB)
    # ------------------------------------------------------------------
    print(f"\n[1/4 · EXTRACT] Coletando e abrindo fontes brutas do exercício {ano}...")
    zip_b3 = pasta_raw / nome_arquivo(ano)
    if not zip_b3.exists():
        baixar_ano(ano, pasta_raw)

    csv_cad_cvm = pasta_raw / "cad_cia_aberta.csv"
    if not csv_cad_cvm.exists():
        baixar_cadastro_cvm(pasta_raw)

    zip_dfp_cvm = pasta_raw / nome_arquivo_dfp(ano)
    if not zip_dfp_cvm.exists():
        baixar_dfp_ano(ano, pasta_raw)

    macro_por_data = _obter_series_bcb_ano(ano, pasta_raw, pasta_saida)
    print(f"  • BCB (API SGS {ano}) : {len(macro_por_data):,} datas extraídas")

    # ------------------------------------------------------------------
    # 2. TRANSFORM (Parsing posicional B3, contábil CVM, limpeza e conciliação)
    # ------------------------------------------------------------------
    print(f"\n[2/4 · TRANSFORM] Padronizando registros brutos e conciliando B3 <-> CVM...")
    empresas_cvm = ler_cadastro_cvm(csv_cad_cvm) if csv_cad_cvm.exists() else []
    fundamentos_ano = list(ler_arquivo_dfp_zip(zip_dfp_cvm)) if zip_dfp_cvm.exists() else []

    catalogo_emp, cnpj_para_id, resolver_emp = _conciliar_em_memoria(empresas_cvm, fundamentos_ano)

    tickers_meta: dict[str, tuple[int, str, str]] = {}
    linhas_mercado: list[tuple] = []
    bdrs_descartados = 0
    zeros_descartados = 0

    for reg in filtrar_mercado_vista(ler_arquivo_zip(zip_b3)):
        if reg.tipo_mercado != "010" or reg.codigo_bdi != "02":
            continue
        tkr = reg.ticker.strip().upper()
        if not eh_acao_brasileira(tkr, reg.especificacao, reg.codigo_isin):
            bdrs_descartados += 1
            continue
        if tickers_filtro and tkr not in tickers_filtro:
            continue

        fator = Decimal(reg.fator_cotacao if reg.fator_cotacao > 0 else 1)
        fech = (reg.fechamento / fator).quantize(Decimal("0.0001"))
        if fech <= 0:
            zeros_descartados += 1
            continue

        if tkr not in tickers_meta:
            emp_id = resolver_emp(tkr, reg.nome_resumido_empresa)
            tickers_meta[tkr] = (len(tickers_meta) + 1, emp_id, reg.codigo_isin or None)

        atv_id, emp_id, _isin = tickers_meta[tkr]
        data_id = int(reg.data_pregao.strftime("%Y%m%d"))
        linhas_mercado.append((
            data_id,
            reg.data_pregao,
            tkr,
            atv_id,
            emp_id,
            (reg.abertura / fator).quantize(Decimal("0.0001")),
            (reg.maxima / fator).quantize(Decimal("0.0001")),
            (reg.minima / fator).quantize(Decimal("0.0001")),
            fech,
            (reg.medio / fator).quantize(Decimal("0.0001")),
            reg.volume_negociado.quantize(Decimal("0.01")),
            reg.numero_negocios,
            reg.quantidade_negociada,
        ))

    # Grava CSV da amostra tratada em data/processed/amostra/
    csv_amostra_b3 = pasta_saida / f"cotacoes_amostra_{ano}.csv"
    with open(csv_amostra_b3, mode="w", encoding="utf-8-sig", newline="") as f:
        esc = csv.writer(f, delimiter=";", lineterminator="\r\n")
        esc.writerow([
            "data", "ticker", "abertura", "maxima", "minima",
            "fechamento", "preco_medio", "volume", "negocios", "titulos",
        ])
        for m in linhas_mercado:
            esc.writerow([m[1].isoformat(), m[2], m[5], m[6], m[7], m[8], m[9], m[10], m[11], m[12]])

    print(
        f"  • B3 ({zip_b3.name}) : {len(linhas_mercado):,} cotações válidas de {len(tickers_meta)} ações BR "
        f"({bdrs_descartados:,} registros de BDRs expurgados)"
    )
    print(
        f"  • CVM ({zip_dfp_cvm.name}): {len(fundamentos_ano):,} balanços padronizados (MIL -> R$)"
    )
    print(f"  • CSV da amostra salvo em: {csv_amostra_b3}")

    # ------------------------------------------------------------------
    # 3. LOAD (Recriação limpa e carga via COPY em dw_amostra.*)
    # ------------------------------------------------------------------
    print(f"\n[3/4 · LOAD] Recriando e populando o Esquema Estrela '{SCHEMA_AMOSTRA}' no PostgreSQL...")
    preparar_schema_amostra(apenas_vazio=False)

    # Restringe dim_empresa apenas às empresas relevantes (que têm ativo na amostra ou balanço no ano)
    emp_ids_usados = {meta[1] for meta in tickers_meta.values()} | {
        cnpj_para_id[f.cnpj] for f in fundamentos_ano if f.cnpj in cnpj_para_id
    }
    setores_unicos = sorted({catalogo_emp[eid][3] for eid in emp_ids_usados})
    mapa_setor_id = {nome_s: idx + 1 for idx, nome_s in enumerate(setores_unicos)}

    todas_datas = (
        {m[1] for m in linhas_mercado}
        | {f.data_referencia for f in fundamentos_ano}
        | set(macro_por_data.keys())
    )

    conexao = conectar()
    try:
        with conexao.cursor() as cur:
            # 3.1 dim_setor via COPY
            with cur.copy(
                f"COPY {SCHEMA_AMOSTRA}.dim_setor (setor_id, setor, subsetor, segmento) FROM STDIN"
            ) as cp_s:
                for s, sid in mapa_setor_id.items():
                    cp_s.write_row((sid, s, s, "Companhia Aberta"))

            # 3.2 dim_empresa via COPY
            with cur.copy(
                f"COPY {SCHEMA_AMOSTRA}.dim_empresa "
                "(empresa_id, cnpj, nome_razao_social, nome_pregao, setor_id) FROM STDIN"
            ) as cp_e:
                for eid in sorted(emp_ids_usados):
                    cp_e.write_row((
                        eid,
                        catalogo_emp[eid][0],
                        catalogo_emp[eid][1][:150],
                        catalogo_emp[eid][2][:100],
                        mapa_setor_id[catalogo_emp[eid][3]],
                    ))

            # 3.3 dim_ativo via COPY
            with cur.copy(
                f"COPY {SCHEMA_AMOSTRA}.dim_ativo "
                "(ativo_id, empresa_id, ticker, codigo_isin, tipo_ativo, mercado, esta_ativo) FROM STDIN"
            ) as cp_a:
                for tkr, (atv_id, emp_id, isin) in sorted(tickers_meta.items()):
                    cp_a.write_row((atv_id, emp_id, tkr, isin, "ACAO", "B3 - Mercado à Vista", True))

            # 3.4 dim_data
            cur.execute("CREATE TEMP TABLE tmp_datas_amostra (dt DATE) ON COMMIT DROP")
            with cur.copy("COPY tmp_datas_amostra (dt) FROM STDIN") as cp:
                for dt in sorted(todas_datas):
                    cp.write_row((dt,))
            cur.execute(f"""
                INSERT INTO {SCHEMA_AMOSTRA}.dim_data (
                    data_id, data_completa, ano, trimestre, nome_trimestre,
                    mes, nome_mes, ano_mes, dia, dia_semana, nome_dia_semana,
                    eh_dia_util, eh_fim_semana
                )
                SELECT
                    CAST(TO_CHAR(dt, 'YYYYMMDD') AS INTEGER),
                    dt,
                    EXTRACT(YEAR FROM dt)::SMALLINT,
                    EXTRACT(QUARTER FROM dt)::SMALLINT,
                    'T' || EXTRACT(QUARTER FROM dt)::TEXT,
                    EXTRACT(MONTH FROM dt)::SMALLINT,
                    TO_CHAR(dt, 'TMMonth'),
                    TO_CHAR(dt, 'YYYY-MM'),
                    EXTRACT(DAY FROM dt)::SMALLINT,
                    (EXTRACT(DOW FROM dt)::SMALLINT + 1),
                    TO_CHAR(dt, 'TMDay'),
                    CASE WHEN EXTRACT(DOW FROM dt) IN (0, 6) THEN FALSE ELSE TRUE END,
                    CASE WHEN EXTRACT(DOW FROM dt) IN (0, 6) THEN TRUE ELSE FALSE END
                FROM tmp_datas_amostra
            """)

            # 3.5 fact_mercado via COPY
            with cur.copy(f"""
                COPY {SCHEMA_AMOSTRA}.fact_mercado (
                    data_id, ativo_id, empresa_id, setor_id,
                    preco_abertura, preco_maximo, preco_minimo, preco_fechamento,
                    preco_medio, volume_financeiro, quantidade_negocios,
                    quantidade_titulos_negociados
                ) FROM STDIN
            """) as cp_m:
                vistos_m: set[tuple[int, int]] = set()
                for m in linhas_mercado:
                    chave = (m[3], m[0])
                    if chave in vistos_m:
                        continue
                    vistos_m.add(chave)
                    sid = mapa_setor_id[catalogo_emp[m[4]][3]]
                    cp_m.write_row((
                        m[0], m[3], m[4], sid,
                        m[5], m[6], m[7], m[8], m[9], m[10], m[11], m[12],
                    ))

            # 3.6 fact_fundamentos via COPY
            fund_unicos: dict[tuple[int, int], tuple] = {}
            for f_cvm in fundamentos_ano:
                eid = cnpj_para_id.get(f_cvm.cnpj)
                if eid is None or eid not in emp_ids_usados:
                    continue
                did = int(f_cvm.data_referencia.strftime("%Y%m%d"))
                sid = mapa_setor_id[catalogo_emp[eid][3]]
                fund_unicos[(eid, did)] = (
                    did, eid, sid,
                    f_cvm.receita, f_cvm.lucro_liquido, f_cvm.ebit, f_cvm.ebitda,
                    f_cvm.ativo_total, f_cvm.passivo_total, f_cvm.patrimonio_liquido,
                    f_cvm.divida_bruta, f_cvm.caixa,
                )
            with cur.copy(f"""
                COPY {SCHEMA_AMOSTRA}.fact_fundamentos (
                    data_id, empresa_id, setor_id, receita_liquida, lucro_liquido,
                    ebit, ebitda, ativo_total, passivo_total, patrimonio_liquido,
                    divida_bruta, caixa_equivalentes
                ) FROM STDIN
            """) as cp_f:
                for row_f in fund_unicos.values():
                    cp_f.write_row(row_f)

            # 3.7 fact_macro via COPY
            with cur.copy(f"""
                COPY {SCHEMA_AMOSTRA}.fact_macro (
                    data_id, selic_meta, ipca_mensal, taxa_cambio_dolar,
                    indice_ibc_br, saldo_credito_total, taxa_inadimplencia
                ) FROM STDIN
            """) as cp_mac:
                for dt, vals in sorted(macro_por_data.items()):
                    cp_mac.write_row((
                        int(dt.strftime("%Y%m%d")),
                        vals.get("selic"),
                        vals.get("ipca"),
                        vals.get("dolar"),
                        vals.get("ibc_br"),
                        vals.get("credito_total"),
                        vals.get("inadimplencia"),
                    ))

            # ------------------------------------------------------------------
            # 4. AUDITORIA DA AMOSTRA E PROVA DE ISOLAMENTO DO DW PRINCIPAL
            # ------------------------------------------------------------------
            cur.execute(f"""
                SELECT
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.dim_empresa),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.dim_ativo),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.dim_setor),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.dim_data),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.fact_mercado),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.fact_fundamentos),
                    (SELECT COUNT(*) FROM {SCHEMA_AMOSTRA}.fact_macro),
                    (SELECT COUNT(*) FROM dw.fact_mercado)
            """)
            c_emp, c_atv, c_set, c_dt, c_fm, c_ff, c_fmac, dw_principal_intacto = cur.fetchone()

            cur.execute(f"""
                SELECT
                    d.data_completa,
                    a.ticker,
                    LEFT(e.nome_razao_social, 24),
                    fm.preco_fechamento,
                    fm.preco_medio,
                    ROUND(ff.receita_liquida / 1e9, 2),
                    ROUND(ff.lucro_liquido / 1e9, 2),
                    fmac.selic_meta,
                    fmac.taxa_cambio_dolar
                FROM {SCHEMA_AMOSTRA}.fact_mercado fm
                JOIN {SCHEMA_AMOSTRA}.dim_data    d ON d.data_id    = fm.data_id
                JOIN {SCHEMA_AMOSTRA}.dim_ativo   a ON a.ativo_id   = fm.ativo_id
                JOIN {SCHEMA_AMOSTRA}.dim_empresa e ON e.empresa_id = fm.empresa_id
                JOIN LATERAL (
                    SELECT receita_liquida, lucro_liquido
                    FROM {SCHEMA_AMOSTRA}.fact_fundamentos f
                    WHERE f.empresa_id = fm.empresa_id
                    ORDER BY f.data_id DESC LIMIT 1
                ) ff ON TRUE
                LEFT JOIN {SCHEMA_AMOSTRA}.fact_macro fmac ON fmac.data_id = fm.data_id
                WHERE fm.data_id = (SELECT MAX(data_id) FROM {SCHEMA_AMOSTRA}.fact_mercado)
                  AND a.ticker IN ('ABEV3', 'ITUB4', 'PETR4', 'VALE3', 'WEGE3')
                ORDER BY a.ticker
            """)
            amostra_linhas = cur.fetchall()

        conexao.commit()
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()

    duracao = round(time.perf_counter() - t0, 2)

    print(f"\n[4/4 · CONCLUÍDO EM {duracao}s] RESUMO DO SCHEMA '{SCHEMA_AMOSTRA}' NO PGADMIN:")
    print("-" * 82)
    print(f"  • {SCHEMA_AMOSTRA}.dim_empresa      : {c_emp:>8,} empresas")
    print(f"  • {SCHEMA_AMOSTRA}.dim_ativo        : {c_atv:>8,} ações brasileiras")
    print(f"  • {SCHEMA_AMOSTRA}.dim_setor        : {c_set:>8,} setores")
    print(f"  • {SCHEMA_AMOSTRA}.dim_data         : {c_dt:>8,} datas do calendário")
    print(f"  • {SCHEMA_AMOSTRA}.fact_mercado     : {c_fm:>8,} cotações diárias ({ano})")
    print(f"  • {SCHEMA_AMOSTRA}.fact_fundamentos : {c_ff:>8,} balanços DFP ({ano})")
    print(f"  • {SCHEMA_AMOSTRA}.fact_macro       : {c_fmac:>8,} registros BCB ({ano})")
    print(f"  ✓ Isolamento garantido: dw.fact_mercado principal permanece intacto ({dw_principal_intacto:,} linhas)")

    if amostra_linhas:
        print(f"\n  Prévia cruzada gravada em '{SCHEMA_AMOSTRA}' (consulte no pgAdmin):")
        print(
            f"  {'DATA':<11} {'TICKER':<7} {'EMPRESA':<25} {'FECH B3':>9} "
            f"{'MÉDIO B3':>9} {'RECEITA':>11} {'LUCRO':>10} {'SELIC':>7}"
        )
        for dt_c, tkr, emp_n, prc, med, r_bi, l_bi, sel, _dol in amostra_linhas:
            sel_str = f"{sel:.2f}%" if sel is not None else "N/D"
            print(
                f"  {str(dt_c):<11} {tkr:<7} {emp_n:<25} R$ {prc:>6.2f} "
                f"R$ {med:>6.2f} R$ {r_bi:>5.2f} bi R$ {l_bi:>4.2f} bi {sel_str:>7}"
            )
    print("=" * 82)

    return {
        "schema": SCHEMA_AMOSTRA,
        "ano": ano,
        "duracao_segundos": duracao,
        "fact_mercado": c_fm,
        "fact_fundamentos": c_ff,
        "fact_macro": c_fmac,
        "dw_principal_intacto": dw_principal_intacto,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Executa o ETL real de uma amostra anual em um schema isolado (dw_amostra) sem tocar em public ou dw"
    )
    parser.add_argument(
        "--ano",
        type=int,
        default=2025,
        help="ano bruto a extrair, transformar e carregar em dw_amostra (padrão: 2025)",
    )
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="opcional: lista de tickers separados por vírgula (ex: WEGE3,PETR4,VALE3,ITUB4)",
    )
    parser.add_argument(
        "--limpar",
        action="store_true",
        help="recria o schema dw_amostra totalmente VAZIO (0 linhas) para mostrar o 'antes' no pgAdmin",
    )
    args = parser.parse_args()

    if args.limpar:
        preparar_schema_amostra(apenas_vazio=True)
        return

    filtro = (
        {t.strip().upper() for t in args.tickers.split(",") if t.strip()}
        if args.tickers
        else None
    )
    executar_etl_amostra(ano=args.ano, tickers_filtro=filtro)


if __name__ == "__main__":
    main()
