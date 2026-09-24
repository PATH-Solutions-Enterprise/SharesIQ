-- ============================================================
-- SharesIQ - Data Warehouse Dimensional Schema
-- Disciplina: COM11075 - Tópicos Especiais em BD II (UFES)
-- Modelo: Esquema Estrela (Star Schema)
-- SGBD: PostgreSQL 18+
-- ============================================================

CREATE SCHEMA IF NOT EXISTS dw;

-- ============================================================
-- 1. DIMENSÕES
-- ============================================================

-- ------------------------------------------------------------
-- 1.1 DIM_DATA
-- Granularidade: Diária
-- Hierarquia: Ano -> Trimestre -> Mês -> Dia
-- ------------------------------------------------------------
CREATE TABLE dw.dim_data (
    data_id INTEGER PRIMARY KEY, -- Formato YYYYMMDD (ex: 20240102)
    data_completa DATE NOT NULL UNIQUE,
    ano SMALLINT NOT NULL,
    trimestre SMALLINT NOT NULL CHECK (trimestre BETWEEN 1 AND 4),
    nome_trimestre VARCHAR(10) NOT NULL, -- Ex: '1º Trimestre' ou 'T1'
    mes SMALLINT NOT NULL CHECK (mes BETWEEN 1 AND 12),
    nome_mes VARCHAR(20) NOT NULL, -- Ex: 'Janeiro', 'Fevereiro'
    ano_mes VARCHAR(7) NOT NULL, -- Ex: '2024-01'
    dia SMALLINT NOT NULL CHECK (dia BETWEEN 1 AND 31),
    dia_semana SMALLINT NOT NULL CHECK (dia_semana BETWEEN 1 AND 7), -- 1: Domingo ... 7: Sábado
    nome_dia_semana VARCHAR(20) NOT NULL, -- Ex: 'Segunda-feira'
    eh_dia_util BOOLEAN NOT NULL DEFAULT TRUE,
    eh_fim_semana BOOLEAN NOT NULL DEFAULT FALSE
);

-- ------------------------------------------------------------
-- 1.2 DIM_SETOR
-- Hierarquia Setorial B3: Setor Econômico -> Subsetor -> Segmento
-- ------------------------------------------------------------
CREATE TABLE dw.dim_setor (
    setor_id BIGSERIAL PRIMARY KEY,
    setor VARCHAR(100) NOT NULL,       -- Nível 1: Ex: 'Financeiro'
    subsetor VARCHAR(100) NOT NULL,    -- Nível 2: Ex: 'Intermediários Financeiros'
    segmento VARCHAR(100) NOT NULL,    -- Nível 3: Ex: 'Bancos'
    CONSTRAINT uq_dw_setor_hierarquia UNIQUE (setor, subsetor, segmento)
);

-- ------------------------------------------------------------
-- 1.3 DIM_EMPRESA
-- Cadastro institucional e atributos das companhias
-- ------------------------------------------------------------
CREATE TABLE dw.dim_empresa (
    empresa_id BIGINT PRIMARY KEY,     -- Mapeado do operational ID ou SK
    cnpj VARCHAR(18) UNIQUE,
    nome_razao_social VARCHAR(150) NOT NULL,
    nome_pregao VARCHAR(100),
    setor_id BIGINT REFERENCES dw.dim_setor(setor_id),
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 1.4 DIM_ATIVO
-- Ações e papéis negociados em bolsa
-- ------------------------------------------------------------
CREATE TABLE dw.dim_ativo (
    ativo_id BIGINT PRIMARY KEY,       -- Mapeado do operational ID ou SK
    empresa_id BIGINT NOT NULL REFERENCES dw.dim_empresa(empresa_id),
    ticker VARCHAR(20) NOT NULL UNIQUE,
    codigo_isin VARCHAR(20),
    tipo_ativo VARCHAR(30) NOT NULL DEFAULT 'ACAO', -- Ação ON, PN, Unit, etc.
    mercado VARCHAR(50) NOT NULL DEFAULT 'B3 - Mercado à Vista',
    esta_ativo BOOLEAN NOT NULL DEFAULT TRUE
);


-- ============================================================
-- 2. TABELAS FATO
-- ============================================================

-- ------------------------------------------------------------
-- 2.1 FACT_MERCADO (Fato Principal)
-- Granularidade: 1 registro por ativo por pregão (dia)
-- Medidas: Preços diários, volume financeiro e quantidade de negócios
-- ------------------------------------------------------------
CREATE TABLE dw.fact_mercado (
    id BIGSERIAL PRIMARY KEY,
    data_id INTEGER NOT NULL REFERENCES dw.dim_data(data_id),
    ativo_id BIGINT NOT NULL REFERENCES dw.dim_ativo(ativo_id),
    empresa_id BIGINT NOT NULL REFERENCES dw.dim_empresa(empresa_id),
    setor_id BIGINT REFERENCES dw.dim_setor(setor_id),

    -- Medidas de preço
    preco_abertura NUMERIC(15, 4),
    preco_maximo NUMERIC(15, 4),
    preco_minimo NUMERIC(15, 4),
    preco_fechamento NUMERIC(15, 4),
    preco_medio NUMERIC(15, 4),

    -- Medidas de liquidez e volume
    volume_financeiro NUMERIC(22, 2),
    quantidade_negocios INTEGER,
    quantidade_titulos_negociados BIGINT,

    CONSTRAINT uq_fact_mercado_ativo_data UNIQUE (ativo_id, data_id)
);

-- ------------------------------------------------------------
-- 2.2 FACT_FUNDAMENTOS (Extensão Dimensional)
-- Granularidade: 1 registro por empresa por data de referência (trimestre/ano)
-- Medidas: Indicadores contábeis extraídos de DRE e Balanço Patrimonial (CVM)
-- ------------------------------------------------------------
CREATE TABLE dw.fact_fundamentos (
    id BIGSERIAL PRIMARY KEY,
    data_id INTEGER NOT NULL REFERENCES dw.dim_data(data_id),
    empresa_id BIGINT NOT NULL REFERENCES dw.dim_empresa(empresa_id),
    setor_id BIGINT REFERENCES dw.dim_setor(setor_id),

    -- Medidas contábeis / DRE e Balanço
    receita_liquida NUMERIC(22, 2),
    lucro_liquido NUMERIC(22, 2),
    ebit NUMERIC(22, 2),
    ebitda NUMERIC(22, 2),
    ativo_total NUMERIC(22, 2),
    passivo_total NUMERIC(22, 2),
    patrimonio_liquido NUMERIC(22, 2),
    divida_bruta NUMERIC(22, 2),
    caixa_equivalentes NUMERIC(22, 2),

    CONSTRAINT uq_fact_fundamentos_empresa_data UNIQUE (empresa_id, data_id)
);

-- ------------------------------------------------------------
-- 2.3 FACT_DIVIDENDOS (Extensão Dimensional)
-- Granularidade: 1 evento de provento distribuído por ativo
-- Medidas: Valor nominal distribuído por ação
-- ------------------------------------------------------------
CREATE TABLE dw.fact_dividendos (
    id BIGSERIAL PRIMARY KEY,
    data_com_id INTEGER REFERENCES dw.dim_data(data_id),
    data_pagamento_id INTEGER REFERENCES dw.dim_data(data_id),
    ativo_id BIGINT NOT NULL REFERENCES dw.dim_ativo(ativo_id),
    empresa_id BIGINT NOT NULL REFERENCES dw.dim_empresa(empresa_id),

    tipo_provento VARCHAR(30) NOT NULL, -- Dividendo, JCP, Bonificação
    valor_por_acao NUMERIC(15, 6) NOT NULL CHECK (valor_por_acao >= 0)
);

-- ------------------------------------------------------------
-- 2.4 FACT_MACRO (Extensão Dimensional)
-- Granularidade: Diária / Periódica
-- Medidas: Variáveis macroeconômicas do Banco Central do Brasil (SGS)
-- ------------------------------------------------------------
CREATE TABLE dw.fact_macro (
    id BIGSERIAL PRIMARY KEY,
    data_id INTEGER NOT NULL UNIQUE REFERENCES dw.dim_data(data_id),

    selic_meta NUMERIC(10, 4),
    ipca_mensal NUMERIC(10, 4),
    taxa_cambio_dolar NUMERIC(15, 6),
    indice_ibc_br NUMERIC(15, 4),
    saldo_credito_total NUMERIC(22, 2),
    taxa_inadimplencia NUMERIC(10, 4)
);


-- ============================================================
-- 3. ÍNDICES DE PERFORMANCE ANALÍTICA (OLAP)
-- ============================================================

-- Índices da Tabela Fato Principal
CREATE INDEX idx_fact_mercado_data ON dw.fact_mercado(data_id);
CREATE INDEX idx_fact_mercado_ativo ON dw.fact_mercado(ativo_id);
CREATE INDEX idx_fact_mercado_empresa ON dw.fact_mercado(empresa_id);
CREATE INDEX idx_fact_mercado_setor ON dw.fact_mercado(setor_id);
CREATE INDEX idx_fact_mercado_ativo_data ON dw.fact_mercado(ativo_id, data_id);

-- Índices de Fatos Complementares
CREATE INDEX idx_fact_fundamentos_empresa ON dw.fact_fundamentos(empresa_id);
CREATE INDEX idx_fact_fundamentos_data ON dw.fact_fundamentos(data_id);
CREATE INDEX idx_fact_dividendos_ativo ON dw.fact_dividendos(ativo_id);
CREATE INDEX idx_fact_dividendos_data_pag ON dw.fact_dividendos(data_pagamento_id);
CREATE INDEX idx_fact_macro_data ON dw.fact_macro(data_id);

-- Índices de Dimensões para buscas textuais e junções
CREATE INDEX idx_dim_ativo_ticker ON dw.dim_ativo(ticker);
CREATE INDEX idx_dim_empresa_setor ON dw.dim_empresa(setor_id);
CREATE INDEX idx_dim_data_ano_mes ON dw.dim_data(ano, mes);

