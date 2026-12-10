-- ============================================================
-- SharesIQ · Queries SQL prontas para o Metabase (Schema: dw)
-- Central com 5 Dashboards Cruzados (B3 x CVM x Banco Central)
-- ============================================================

-- ------------------------------------------------------------
-- DASHBOARD 1: DESEMPENHO, LIQUIDEZ & TENDÊNCIA TEMPORAL (B3)
-- ------------------------------------------------------------
-- 1A. Evolução Mensal (Mês a Mês) do Volume e Retorno Médio (Ex: 2025)
SELECT
    ano_mes,
    ROUND(SUM(volume_financeiro_mes) / 1e9, 2) AS volume_bi_brl,
    SUM(quantidade_negocios_mes)               AS total_negocios,
    ROUND(AVG(retorno_mensal_pct) FILTER (
        WHERE pregoes >= 5 AND retorno_mensal_pct BETWEEN -70 AND 150
    ), 2)                                      AS retorno_medio_pct
FROM dw.vw_mercado_mensal
WHERE ano = 2025
GROUP BY ano_mes
ORDER BY ano_mes ASC;

-- 1B. Top 15 Ativos por Retorno no Ano (com liquidez)
SELECT
    ticker,
    nome_razao_social,
    setor,
    preco_inicial,
    preco_final,
    preco_medio_ano,
    retorno_acumulado_pct,
    ROUND(volume_financeiro_total / 1e9, 2) AS volume_bi_brl,
    roe_pct,
    spread_roic_selic_pp
FROM dw.vw_integrado_3_bases
WHERE ano = 2025
  AND pregoes >= 15
  AND volume_financeiro_total >= 50000000
ORDER BY retorno_acumulado_pct DESC NULLS LAST
LIMIT 15;


-- ------------------------------------------------------------
-- DASHBOARD 2: CICLOS MACROECONÔMICOS VS. RETORNO DA BOLSA (BCB x B3)
-- ------------------------------------------------------------
SELECT
    mac.ano_mes,
    mac.selic_media_pct,
    mac.ipca_mensal_pct,
    mac.dolar_ptax_medio,
    mac.ibc_br,
    mac.inadimplencia_pct,
    ROUND(AVG(m.retorno_mensal_pct) FILTER (
        WHERE m.pregoes >= 5 AND m.retorno_mensal_pct BETWEEN -70 AND 150
    ), 2) AS retorno_medio_b3_pct
FROM dw.vw_macro_mensal mac
LEFT JOIN dw.vw_mercado_mensal m
       ON m.ano = mac.ano AND m.mes = mac.mes
WHERE mac.ano = 2025
GROUP BY mac.ano_mes, mac.selic_media_pct, mac.ipca_mensal_pct,
         mac.dolar_ptax_medio, mac.ibc_br, mac.inadimplencia_pct
ORDER BY mac.ano_mes ASC;


-- ------------------------------------------------------------
-- DASHBOARD 3: COMPARATIVO SETORIAL & CRIAÇÃO DE VALOR (B3 x CVM x BCB)
-- ------------------------------------------------------------
SELECT
    setor,
    COUNT(DISTINCT empresa_id)                                AS qtd_empresas,
    ROUND(SUM(volume_financeiro_total) / 1e9, 2)              AS volume_b3_bi,
    ROUND(AVG(retorno_acumulado_pct) FILTER (
        WHERE pregoes >= 15 AND retorno_acumulado_pct BETWEEN -90 AND 400
    ), 2)                                                     AS retorno_medio_pct,
    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_medio_pct,
    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_medio_pct,
    ROUND(AVG(spread_roic_selic_pp) FILTER (
        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
    ), 2)                                                     AS spread_roic_selic_pp
FROM dw.vw_integrado_3_bases
WHERE ano = 2025
GROUP BY setor
ORDER BY volume_b3_bi DESC NULLS LAST
LIMIT 12;


-- ------------------------------------------------------------
-- DASHBOARD 4: FUNDAMENTOS CORPORATIVOS, MARGENS & ALAVANCAGEM (CVM x B3)
-- ------------------------------------------------------------
-- 4A. Evolução Plurianual de Receita, EBITDA e Lucro Líquido (R$ bi)
SELECT
    ano,
    COUNT(DISTINCT empresa_id)                       AS empresas_dfp,
    ROUND(SUM(receita_liquida) / 1e9, 2)             AS receita_bi_brl,
    ROUND(SUM(ebitda) / 1e9, 2)                      AS ebitda_bi_brl,
    ROUND(SUM(lucro_liquido) / 1e9, 2)               AS lucro_bi_brl,
    ROUND(AVG(margem_liquida_pct) FILTER (
        WHERE margem_liquida_pct BETWEEN -50 AND 100
    ), 2)                                            AS margem_liq_media_pct
FROM dw.vw_fundamentos_kpis
WHERE ano BETWEEN 2016 AND 2025
GROUP BY ano
ORDER BY ano ASC;

-- 4B. Ranking de Lucratividade, Margens e Alavancagem (Dívida Líq. / EBITDA)
SELECT
    ticker,
    nome_razao_social,
    setor,
    ROUND(receita_liquida / 1e9, 2) AS receita_bi,
    ROUND(ebitda / 1e9, 2)          AS ebitda_bi,
    ROUND(lucro_liquido / 1e9, 2)   AS lucro_bi,
    ROUND(divida_liquida / 1e9, 2)  AS divida_liq_bi,
    divida_liq_ebitda,
    margem_ebit_pct,
    margem_liquida_pct,
    roe_pct
FROM dw.vw_integrado_3_bases
WHERE ano = 2025
  AND lucro_liquido IS NOT NULL
ORDER BY lucro_liquido DESC NULLS LAST
LIMIT 15;


-- ------------------------------------------------------------
-- DASHBOARD 5: RAIO-X INDIVIDUAL DE COMPANHIA (EX.: WEGE3)
-- ------------------------------------------------------------
SELECT
    m.ano_mes,
    m.preco_final,
    m.preco_medio_mes,
    m.retorno_mensal_pct,
    ROUND(m.volume_financeiro_mes / 1e6, 2) AS volume_mi_brl,
    mac.selic_media_pct,
    mac.dolar_ptax_medio
FROM dw.vw_mercado_mensal m
LEFT JOIN dw.vw_macro_mensal mac
       ON mac.ano = m.ano AND mac.mes = m.mes
WHERE m.ticker = 'WEGE3'
  AND m.ano = 2025
ORDER BY m.ano_mes ASC;
