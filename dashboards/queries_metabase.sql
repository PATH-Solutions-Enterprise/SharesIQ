-- ============================================================
-- SharesIQ · Queries SQL prontas para o Metabase (Schema: dw)
-- Período Histórico Completo: 2016 a 2026 (10+ anos)
-- ============================================================

-- ------------------------------------------------------------
-- DASHBOARD 1A: VOLUME FINANCEIRO & RETORNO MENSAL B3 (2016–2026)
-- ------------------------------------------------------------
SELECT
    ano_mes AS periodo,
    ROUND(SUM(volume_financeiro_mes) / 1e9, 2) AS volume_bi_brl,
    ROUND(AVG(retorno_mensal_pct) FILTER (
        WHERE pregoes >= 5 AND retorno_mensal_pct BETWEEN -70 AND 150
    ), 2) AS retorno_medio_pct
FROM dw.vw_mercado_mensal
WHERE ano BETWEEN 2016 AND 2026
GROUP BY ano_mes
ORDER BY ano_mes ASC;

-- ------------------------------------------------------------
-- DASHBOARD 1B: TOP 15 ATIVOS POR RETORNO ACUMULADO (2016–2026)
-- ------------------------------------------------------------
WITH janela AS (
    SELECT
        ticker,
        nome_razao_social AS companhia,
        setor,
        FIRST_VALUE(preco_inicial) OVER (PARTITION BY ticker ORDER BY ano ASC)  AS px_ini,
        FIRST_VALUE(preco_final)   OVER (PARTITION BY ticker ORDER BY ano DESC) AS px_fim,
        ano,
        volume_financeiro_total,
        roe_pct,
        spread_roic_selic_pp
    FROM dw.vw_integrado_3_bases
    WHERE ano BETWEEN 2016 AND 2026
      AND pregoes >= 15
)
SELECT
    ticker,
    MAX(companhia)                                                 AS companhia,
    MAX(setor)                                                     AS setor,
    COUNT(DISTINCT ano)                                            AS anos_listado,
    ROUND(MAX(px_ini), 2)                                          AS preco_inicial,
    ROUND(MAX(px_fim), 2)                                          AS preco_final,
    ROUND(((MAX(px_fim) / NULLIF(MAX(px_ini), 0)) - 1) * 100, 2)   AS retorno_periodo_pct,
    ROUND(SUM(volume_financeiro_total) / 1e9, 2)                   AS volume_total_bi_brl,
    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_medio_pct,
    ROUND(AVG(spread_roic_selic_pp) FILTER (
        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
    ), 2)                                                          AS spread_medio_pp
FROM janela
GROUP BY ticker
HAVING SUM(volume_financeiro_total) >= 500000000
   AND MAX(px_ini) > 0
ORDER BY retorno_periodo_pct DESC NULLS LAST
LIMIT 15;


-- ------------------------------------------------------------
-- DASHBOARD 2: CICLOS MACRO (SELIC & IPCA) VS. RETORNO B3 (2016–2026)
-- ------------------------------------------------------------
SELECT
    mac.ano_mes AS periodo,
    ROUND(AVG(m.retorno_mensal_pct) FILTER (
        WHERE m.pregoes >= 5 AND m.retorno_mensal_pct BETWEEN -70 AND 150
    ), 2) AS retorno_b3_pct,
    mac.selic_media_pct AS selic_pct,
    mac.ipca_mensal_pct AS ipca_pct
FROM dw.vw_macro_mensal mac
LEFT JOIN dw.vw_mercado_mensal m
       ON m.ano = mac.ano AND m.mes = mac.mes
WHERE mac.ano BETWEEN 2016 AND 2026
GROUP BY mac.ano_mes, mac.selic_media_pct, mac.ipca_mensal_pct
ORDER BY mac.ano_mes ASC;


-- ------------------------------------------------------------
-- DASHBOARD 3: COMPARATIVO SETORIAL HISTÓRICO (2016–2026)
-- ------------------------------------------------------------
SELECT
    setor,
    ROUND(SUM(volume_financeiro_total) / 1e9, 2) AS volume_b3_bi,
    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_medio_pct,
    ROUND(AVG(spread_roic_selic_pp) FILTER (
        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
    ), 2) AS spread_roic_selic_pp
FROM dw.vw_integrado_3_bases
WHERE ano BETWEEN 2016 AND 2026
GROUP BY setor
ORDER BY volume_b3_bi DESC NULLS LAST
LIMIT 10;


-- ------------------------------------------------------------
-- DASHBOARD 4A: EVOLUÇÃO PLURIANUAL CVM (2016–2025 · R$ BI)
-- ------------------------------------------------------------
SELECT
    ano::text AS ano_ref,
    ROUND(SUM(receita_liquida) / 1e9, 2) AS receita_bi_brl,
    ROUND(SUM(ebitda) / 1e9, 2)          AS ebitda_bi_brl,
    ROUND(SUM(lucro_liquido) / 1e9, 2)   AS lucro_bi_brl
FROM dw.vw_fundamentos_kpis
WHERE ano BETWEEN 2016 AND 2026
GROUP BY ano
HAVING COUNT(DISTINCT empresa_id) >= 15
ORDER BY ano ASC;


-- ------------------------------------------------------------
-- DASHBOARD 4B: RANKING PLURIANUAL DE LUCRATIVIDADE & ALAVANCAGEM (2016–2026)
-- ------------------------------------------------------------
WITH dedup_anual AS (
    SELECT DISTINCT ON (empresa_id, ano)
        empresa_id, ano, ticker, nome_razao_social AS companhia, setor,
        receita_liquida, ebitda, lucro_liquido, divida_liquida,
        divida_liq_ebitda, margem_ebit_pct, margem_liquida_pct, roe_pct
    FROM dw.vw_integrado_3_bases
    WHERE ano BETWEEN 2016 AND 2026
      AND lucro_liquido IS NOT NULL
      AND receita_liquida > 0
    ORDER BY empresa_id, ano, volume_financeiro_total DESC NULLS LAST
)
SELECT
    MAX(ticker)                                                   AS ticker,
    MAX(companhia)                                                AS companhia,
    MAX(setor)                                                    AS setor,
    COUNT(DISTINCT ano)                                           AS anos_dfp,
    ROUND(SUM(receita_liquida) / 1e9, 2)                          AS receita_acum_bi,
    ROUND(SUM(ebitda) / 1e9, 2)                                   AS ebitda_acum_bi,
    ROUND(SUM(lucro_liquido) / 1e9, 2)                            AS lucro_acum_bi,
    ROUND(AVG(divida_liq_ebitda) FILTER (
        WHERE divida_liq_ebitda BETWEEN -5 AND 15
    ), 2)                                                         AS div_liq_ebitda_med,
    ROUND(AVG(margem_ebit_pct) FILTER (
        WHERE margem_ebit_pct BETWEEN -50 AND 100
    ), 2)                                                         AS margem_ebit_med_pct,
    ROUND(AVG(margem_liquida_pct) FILTER (
        WHERE margem_liquida_pct BETWEEN -50 AND 100
    ), 2)                                                         AS margem_liq_med_pct,
    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_med_pct
FROM dedup_anual
GROUP BY empresa_id
ORDER BY lucro_acum_bi DESC NULLS LAST
LIMIT 15;


-- ------------------------------------------------------------
-- DASHBOARD 5: RAIO-X INDIVIDUAL 10 ANOS (2016–2026 · EX.: WEGE3)
-- ------------------------------------------------------------
SELECT
    m.ano_mes AS periodo,
    m.preco_final AS fechamento_brl,
    m.preco_medio_mes AS preco_medio_brl,
    mac.selic_media_pct AS selic_pct
FROM dw.vw_mercado_mensal m
LEFT JOIN dw.vw_macro_mensal mac
       ON mac.ano = m.ano AND mac.mes = m.mes
WHERE UPPER(m.ticker) = 'WEGE3'
  AND m.ano BETWEEN 2016 AND 2026
ORDER BY m.ano_mes ASC;


-- ------------------------------------------------------------
-- SIMULADOR HISTÓRICO 10 ANOS (2016-01-04 -> 2026-09-30 · R$ 10 MIL)
-- ------------------------------------------------------------
WITH params AS (
    SELECT DATE '2016-01-04' AS dt_ini, DATE '2026-09-30' AS dt_fim, 10000.00::numeric AS aporte
),
ipca_f AS (
    SELECT COALESCE(EXP(SUM(LN(1 + COALESCE(ipca_mensal_pct, 0) / 100.0))), 1.0) AS fator_ipca
    FROM dw.vw_macro_mensal, params
    WHERE data_mes BETWEEN DATE_TRUNC('month', params.dt_ini) AND DATE_TRUNC('month', params.dt_fim)
),
base_ativos AS (
    SELECT
        da.ticker,
        de.nome_razao_social AS companhia,
        FIRST_VALUE(fm.preco_fechamento) OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa ASC)  AS px_ini,
        FIRST_VALUE(fm.preco_fechamento) OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa DESC) AS px_fim,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa DESC) AS rn
    FROM dw.fact_mercado fm
    JOIN dw.dim_data dd ON dd.data_id = fm.data_id
    JOIN dw.dim_ativo da ON da.ativo_id = fm.ativo_id
    JOIN dw.dim_empresa de ON de.empresa_id = fm.empresa_id
    CROSS JOIN params
    WHERE da.ticker IN ('WEGE3','PETR4','VALE3','ITUB4','BBAS3','PRIO3','SUZB3','ABEV3','RADL3','RENT3')
      AND dd.data_completa BETWEEN params.dt_ini AND params.dt_fim
      AND fm.preco_fechamento > 0
)
SELECT
    b.ticker,
    b.companhia,
    ROUND(b.px_ini, 2) AS preco_compra,
    ROUND(b.px_fim, 2) AS preco_venda,
    ROUND((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim, 2) AS bruto_final_brl,
    ROUND(
        ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003)
        - GREATEST(0, ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003) - p.aporte) * 0.15,
        2
    ) AS liquido_pos_b3_ir_brl,
    ROUND(p.aporte * i.fator_ipca, 2) AS capital_corrigido_ipca_brl,
    ROUND(
        (
            ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003)
            - GREATEST(0, ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003) - p.aporte) * 0.15
        ) - (p.aporte * i.fator_ipca),
        2
    ) AS lucro_liquido_real_brl
FROM base_ativos b
CROSS JOIN params p
CROSS JOIN ipca_f i
WHERE b.rn = 1
ORDER BY lucro_liquido_real_brl DESC;
