-- ============================================================
-- SharesIQ - Camada Analítica de Business Intelligence (Schema dw)
-- Suporta granularidade ANUAL (ano a ano) e MENSAL (mês a mês)
-- e cruzamento das 3 fontes oficiais (B3 x CVM x Banco Central).
-- Usa Materialized Views indexadas sobre fact_mercado (860k+ linhas) para
-- sub-1s em dashboards interativos e no Metabase.
-- ============================================================

-- Recriação segura da camada analítica (sem impacto nas tabelas fato/dimensão)
DROP VIEW IF EXISTS dw.vw_geografico_uf CASCADE;
DROP VIEW IF EXISTS dw.vw_integrado_3_bases CASCADE;
DROP VIEW IF EXISTS dw.vw_mercado_mensal CASCADE;
DROP VIEW IF EXISTS dw.vw_mercado_anual CASCADE;
DROP VIEW IF EXISTS dw.vw_fundamentos_kpis CASCADE;
DROP VIEW IF EXISTS dw.vw_macro_mensal CASCADE;
DROP MATERIALIZED VIEW IF EXISTS dw.mv_mercado_mensal CASCADE;
DROP MATERIALIZED VIEW IF EXISTS dw.mv_mercado_anual CASCADE;

-- 1. MATERIALIZED VIEW: MERCADO & LIQUIDEZ ANUAL POR ATIVO (B3 + Setor CVM)
CREATE MATERIALIZED VIEW dw.mv_mercado_anual AS
WITH ordenado AS (
    SELECT
        dd.ano,
        fm.ativo_id,
        da.ticker,
        fm.empresa_id,
        de.nome_razao_social,
        COALESCE(ds.setor, 'Não Classificado')  AS setor,
        dd.data_completa,
        fm.preco_abertura,
        fm.preco_maximo,
        fm.preco_minimo,
        fm.preco_fechamento,
        fm.preco_medio,
        fm.volume_financeiro,
        fm.quantidade_negocios,
        fm.quantidade_titulos_negociados,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id, dd.ano ORDER BY dd.data_completa ASC)  AS rn_ini,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id, dd.ano ORDER BY dd.data_completa DESC) AS rn_fim
    FROM dw.fact_mercado fm
    JOIN dw.dim_data       dd ON dd.data_id    = fm.data_id
    JOIN dw.dim_ativo      da ON da.ativo_id   = fm.ativo_id
    JOIN dw.dim_empresa    de ON de.empresa_id = fm.empresa_id
    LEFT JOIN dw.dim_setor ds ON ds.setor_id   = fm.setor_id
)
SELECT
    ano,
    ativo_id,
    ticker,
    empresa_id,
    nome_razao_social,
    setor,
    COUNT(*)                                                                AS pregoes,
    MAX(CASE WHEN rn_ini = 1 THEN preco_abertura END)                       AS preco_inicial,
    MAX(CASE WHEN rn_fim = 1 THEN preco_fechamento END)                     AS preco_final,
    MAX(preco_maximo)                                                       AS preco_maximo_ano,
    MIN(preco_minimo)                                                       AS preco_minimo_ano,
    ROUND(AVG(preco_medio), 4)                                              AS preco_medio_ano,
    ROUND(
        ((MAX(CASE WHEN rn_fim = 1 THEN preco_fechamento END)
          / NULLIF(MAX(CASE WHEN rn_ini = 1 THEN preco_abertura END), 0)) - 1) * 100,
        2
    )                                                                       AS retorno_acumulado_pct,
    ROUND(COALESCE(SUM(volume_financeiro), 0), 2)                           AS volume_financeiro_total,
    COALESCE(SUM(quantidade_negocios), 0)                                   AS quantidade_negocios_total,
    COALESCE(SUM(quantidade_titulos_negociados), 0)                         AS titulos_negociados_total
FROM ordenado
GROUP BY ano, ativo_id, ticker, empresa_id, nome_razao_social, setor;

CREATE UNIQUE INDEX idx_mv_merc_anual_pk ON dw.mv_mercado_anual (ano, ativo_id);
CREATE INDEX idx_mv_merc_anual_ano_setor ON dw.mv_mercado_anual (ano, setor);
CREATE INDEX idx_mv_merc_anual_ticker ON dw.mv_mercado_anual (ticker, ano);

CREATE OR REPLACE VIEW dw.vw_mercado_anual AS
SELECT * FROM dw.mv_mercado_anual;


-- 2. MATERIALIZED VIEW: MERCADO & LIQUIDEZ MENSAL POR ATIVO (GRANULARIDADE MÊS A MÊS)
CREATE MATERIALIZED VIEW dw.mv_mercado_mensal AS
WITH ordenado AS (
    SELECT
        dd.ano,
        dd.mes,
        dd.ano_mes,
        fm.ativo_id,
        da.ticker,
        fm.empresa_id,
        de.nome_razao_social,
        COALESCE(ds.setor, 'Não Classificado') AS setor,
        dd.data_completa,
        fm.preco_abertura,
        fm.preco_maximo,
        fm.preco_minimo,
        fm.preco_fechamento,
        fm.preco_medio,
        fm.volume_financeiro,
        fm.quantidade_negocios,
        fm.quantidade_titulos_negociados,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id, dd.ano, dd.mes ORDER BY dd.data_completa ASC)  AS rn_ini,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id, dd.ano, dd.mes ORDER BY dd.data_completa DESC) AS rn_fim
    FROM dw.fact_mercado fm
    JOIN dw.dim_data       dd ON dd.data_id    = fm.data_id
    JOIN dw.dim_ativo      da ON da.ativo_id   = fm.ativo_id
    JOIN dw.dim_empresa    de ON de.empresa_id = fm.empresa_id
    LEFT JOIN dw.dim_setor ds ON ds.setor_id   = fm.setor_id
)
SELECT
    ano,
    mes,
    ano_mes,
    ativo_id,
    ticker,
    empresa_id,
    nome_razao_social,
    setor,
    COUNT(*)                                                                AS pregoes,
    MAX(CASE WHEN rn_ini = 1 THEN preco_abertura END)                       AS preco_inicial,
    MAX(CASE WHEN rn_fim = 1 THEN preco_fechamento END)                     AS preco_final,
    MAX(preco_maximo)                                                       AS preco_maximo_mes,
    MIN(preco_minimo)                                                       AS preco_minimo_mes,
    ROUND(AVG(preco_medio), 4)                                              AS preco_medio_mes,
    ROUND(
        ((MAX(CASE WHEN rn_fim = 1 THEN preco_fechamento END)
          / NULLIF(MAX(CASE WHEN rn_ini = 1 THEN preco_abertura END), 0)) - 1) * 100,
        2
    )                                                                       AS retorno_mensal_pct,
    ROUND(COALESCE(SUM(volume_financeiro), 0), 2)                           AS volume_financeiro_mes,
    COALESCE(SUM(quantidade_negocios), 0)                                   AS quantidade_negocios_mes,
    COALESCE(SUM(quantidade_titulos_negociados), 0)                         AS titulos_negociados_mes
FROM ordenado
GROUP BY ano, mes, ano_mes, ativo_id, ticker, empresa_id, nome_razao_social, setor;

CREATE UNIQUE INDEX idx_mv_merc_mensal_pk ON dw.mv_mercado_mensal (ano, mes, ativo_id);
CREATE INDEX idx_mv_merc_mensal_ano_setor ON dw.mv_mercado_mensal (ano, setor);
CREATE INDEX idx_mv_merc_mensal_ticker ON dw.mv_mercado_mensal (ticker, ano, mes);

CREATE OR REPLACE VIEW dw.vw_mercado_mensal AS
SELECT * FROM dw.mv_mercado_mensal;


-- 3. FUNDAMENTOS CONTÁBEIS E KPIs CALCULADOS (CVM)
CREATE OR REPLACE VIEW dw.vw_fundamentos_kpis AS
SELECT
    dd.ano,
    dd.data_completa                                                        AS data_referencia,
    ff.empresa_id,
    de.cnpj,
    de.nome_razao_social,
    COALESCE(ds.setor, 'Não Classificado')                                  AS setor,
    ff.receita_liquida,
    ff.ebit,
    ff.ebitda,
    ff.lucro_liquido,
    ff.ativo_total,
    ff.passivo_total,
    ff.patrimonio_liquido,
    ff.divida_bruta,
    ff.caixa_equivalentes,
    (COALESCE(ff.divida_bruta, 0) - COALESCE(ff.caixa_equivalentes, 0))     AS divida_liquida,
    CASE
        WHEN ff.patrimonio_liquido > 0 AND ff.lucro_liquido IS NOT NULL
        THEN ROUND((ff.lucro_liquido / ff.patrimonio_liquido) * 100, 2)
        ELSE NULL
    END                                                                     AS roe_pct,
    CASE
        WHEN (COALESCE(ff.patrimonio_liquido, 0) + (COALESCE(ff.divida_bruta, 0) - COALESCE(ff.caixa_equivalentes, 0))) > 0
             AND ff.ebit IS NOT NULL
        THEN ROUND(
            (ff.ebit / (COALESCE(ff.patrimonio_liquido, 0) + (COALESCE(ff.divida_bruta, 0) - COALESCE(ff.caixa_equivalentes, 0)))) * 100,
            2
        )
        ELSE NULL
    END                                                                     AS roic_pct,
    CASE
        WHEN ff.receita_liquida > 0 AND ff.ebit IS NOT NULL
        THEN ROUND((ff.ebit / ff.receita_liquida) * 100, 2)
        ELSE NULL
    END                                                                     AS margem_ebit_pct,
    CASE
        WHEN ff.receita_liquida > 0 AND ff.lucro_liquido IS NOT NULL
        THEN ROUND((ff.lucro_liquido / ff.receita_liquida) * 100, 2)
        ELSE NULL
    END                                                                     AS margem_liquida_pct,
    CASE
        WHEN ff.ebitda > 0
        THEN ROUND(((COALESCE(ff.divida_bruta, 0) - COALESCE(ff.caixa_equivalentes, 0)) / ff.ebitda), 2)
        ELSE NULL
    END                                                                     AS divida_liq_ebitda
FROM dw.fact_fundamentos ff
JOIN dw.dim_data       dd ON dd.data_id    = ff.data_id
JOIN dw.dim_empresa    de ON de.empresa_id = ff.empresa_id
LEFT JOIN dw.dim_setor ds ON ds.setor_id   = ff.setor_id;


-- 4. SÉRIE MACROECONÔMICA MENSAL CONSOLIDADA (BCB)
CREATE OR REPLACE VIEW dw.vw_macro_mensal AS
SELECT
    dd.ano,
    dd.mes,
    dd.ano_mes,
    MIN(dd.data_completa)                                                   AS data_mes,
    ROUND(AVG(fm.selic_meta), 2)                                            AS selic_media_pct,
    ROUND(MAX(fm.ipca_mensal), 2)                                           AS ipca_mensal_pct,
    ROUND(AVG(fm.taxa_cambio_dolar), 4)                                     AS dolar_ptax_medio,
    ROUND(MAX(fm.indice_ibc_br), 2)                                         AS ibc_br,
    ROUND(MAX(fm.saldo_credito_total), 2)                                   AS saldo_credito_mi,
    ROUND(MAX(fm.taxa_inadimplencia), 2)                                    AS inadimplencia_pct
FROM dw.fact_macro fm
JOIN dw.dim_data dd ON dd.data_id = fm.data_id
GROUP BY dd.ano, dd.mes, dd.ano_mes;


-- 5. VISÃO INTEGRADA 3 BASES (B3 x CVM x BCB) POR EMPRESA, TICKER E ANO
CREATE OR REPLACE VIEW dw.vw_integrado_3_bases AS
WITH macro_anual AS (
    SELECT
        ano,
        ROUND(AVG(selic_media_pct), 2)   AS selic_media_ano_pct,
        ROUND(SUM(ipca_mensal_pct), 2)   AS ipca_acumulado_ano_pct,
        ROUND(AVG(dolar_ptax_medio), 4)  AS dolar_medio_ano
    FROM dw.vw_macro_mensal
    GROUP BY ano
)
SELECT
    m.ano,
    m.ticker,
    m.empresa_id,
    m.nome_razao_social,
    m.setor,
    m.pregoes,
    m.preco_inicial,
    m.preco_final,
    m.preco_medio_ano,
    m.retorno_acumulado_pct,
    m.volume_financeiro_total,
    m.quantidade_negocios_total,
    m.titulos_negociados_total,
    f.ano_fundamento,
    f.receita_liquida,
    f.ebit,
    f.ebitda,
    f.lucro_liquido,
    f.divida_liquida,
    f.patrimonio_liquido,
    f.roe_pct,
    f.roic_pct,
    f.margem_ebit_pct,
    f.margem_liquida_pct,
    f.divida_liq_ebitda,
    mac.selic_media_ano_pct,
    mac.ipca_acumulado_ano_pct,
    mac.dolar_medio_ano,
    CASE
        WHEN f.roic_pct IS NOT NULL AND mac.selic_media_ano_pct IS NOT NULL
        THEN ROUND(f.roic_pct - mac.selic_media_ano_pct, 2)
        ELSE NULL
    END AS spread_roic_selic_pp
FROM dw.mv_mercado_anual m
LEFT JOIN LATERAL (
    SELECT
        fk.ano AS ano_fundamento,
        fk.receita_liquida,
        fk.ebit,
        fk.ebitda,
        fk.lucro_liquido,
        fk.divida_liquida,
        fk.patrimonio_liquido,
        fk.roe_pct,
        fk.roic_pct,
        fk.margem_ebit_pct,
        fk.margem_liquida_pct,
        fk.divida_liq_ebitda
    FROM dw.vw_fundamentos_kpis fk
    WHERE fk.empresa_id = m.empresa_id
      AND fk.ano <= m.ano
    ORDER BY fk.ano DESC
    LIMIT 1
) f ON TRUE
LEFT JOIN macro_anual mac
       ON mac.ano = m.ano;
