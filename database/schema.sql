-- ============================================================
-- SharesIQ - Database Schema
-- PostgreSQL
-- ============================================================

-- ============================================================
-- 1. EMPRESAS
-- Informações cadastrais das empresas listadas/monitoradas.
-- ============================================================

CREATE TABLE empresas (
    id BIGSERIAL PRIMARY KEY,
    nome VARCHAR(150) NOT NULL,
    cnpj VARCHAR(18) UNIQUE,
    setor VARCHAR(100),
    subsetor VARCHAR(100),
    segmento VARCHAR(100),
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- ============================================================
-- 2. ATIVOS
-- Ações e outros ativos relacionados a uma empresa.
-- ============================================================

CREATE TABLE ativos (
    id BIGSERIAL PRIMARY KEY,
    empresa_id BIGINT NOT NULL,

    ticker VARCHAR(20) NOT NULL,
    isin VARCHAR(20),
    tipo VARCHAR(30) NOT NULL DEFAULT 'ACAO',
    mercado VARCHAR(50) NOT NULL DEFAULT 'B3',

    ativo BOOLEAN NOT NULL DEFAULT TRUE,

    CONSTRAINT fk_ativos_empresa
        FOREIGN KEY (empresa_id)
        REFERENCES empresas(id)
        ON DELETE CASCADE,

    CONSTRAINT uq_ativos_ticker
        UNIQUE (ticker)
);


-- ============================================================
-- 3. COTAÇÕES
-- Histórico de preços dos ativos.
-- ============================================================

CREATE TABLE cotacoes (
    id BIGSERIAL PRIMARY KEY,

    ativo_id BIGINT NOT NULL,
    data DATE NOT NULL,

    abertura NUMERIC(15, 4),
    maxima NUMERIC(15, 4),
    minima NUMERIC(15, 4),
    fechamento NUMERIC(15, 4),
    preco_medio NUMERIC(15, 4),
    volume NUMERIC(22, 2),
    quantidade_negocios INTEGER,
    quantidade_titulos_negociados BIGINT,

    CONSTRAINT fk_cotacoes_ativo
        FOREIGN KEY (ativo_id)
        REFERENCES ativos(id)
        ON DELETE CASCADE,

    CONSTRAINT uq_cotacoes_ativo_data
        UNIQUE (ativo_id, data),

    CONSTRAINT ck_cotacoes_precos
        CHECK (
            abertura IS NULL OR abertura >= 0
        ),

    CONSTRAINT ck_cotacoes_maxima
        CHECK (
            maxima IS NULL OR maxima >= 0
        ),

    CONSTRAINT ck_cotacoes_minima
        CHECK (
            minima IS NULL OR minima >= 0
        ),

    CONSTRAINT ck_cotacoes_fechamento
        CHECK (
            fechamento IS NULL OR fechamento >= 0
        )
);


-- ============================================================
-- 4. FUNDAMENTOS
-- Indicadores financeiros periódicos das empresas.
-- ============================================================

CREATE TABLE fundamentos (
    id BIGSERIAL PRIMARY KEY,

    empresa_id BIGINT NOT NULL,
    data_referencia DATE NOT NULL,

    receita NUMERIC(22, 2),
    lucro_liquido NUMERIC(22, 2),
    ebit NUMERIC(22, 2),
    ebitda NUMERIC(22, 2),

    ativo_total NUMERIC(22, 2),
    passivo_total NUMERIC(22, 2),
    patrimonio_liquido NUMERIC(22, 2),

    divida_bruta NUMERIC(22, 2),
    caixa NUMERIC(22, 2),

    CONSTRAINT fk_fundamentos_empresa
        FOREIGN KEY (empresa_id)
        REFERENCES empresas(id)
        ON DELETE CASCADE,

    CONSTRAINT uq_fundamentos_empresa_data
        UNIQUE (empresa_id, data_referencia)
);


-- ============================================================
-- 5. DIVIDENDOS
-- Dividendos e JCP distribuídos pelos ativos.
-- ============================================================

CREATE TABLE dividendos (
    id BIGSERIAL PRIMARY KEY,

    ativo_id BIGINT NOT NULL,

    data_com DATE,
    data_pagamento DATE,

    tipo VARCHAR(30) NOT NULL,
    valor_por_acao NUMERIC(15, 6) NOT NULL,

    CONSTRAINT fk_dividendos_ativo
        FOREIGN KEY (ativo_id)
        REFERENCES ativos(id)
        ON DELETE CASCADE,

    CONSTRAINT ck_dividendos_valor
        CHECK (valor_por_acao >= 0)
);


-- ============================================================
-- 6. INDICADORES MACROECONÔMICOS
-- Dados econômicos utilizados nas análises do SharesIQ.
-- ============================================================

CREATE TABLE indicadores_macro (
    id BIGSERIAL PRIMARY KEY,

    data DATE NOT NULL,

    selic NUMERIC(10, 4),
    ipca NUMERIC(10, 4),
    dolar NUMERIC(15, 6),
    ibc_br NUMERIC(15, 4),

    credito_total NUMERIC(22, 2),
    inadimplencia NUMERIC(10, 4),

    CONSTRAINT uq_indicadores_macro_data
        UNIQUE (data)
);


-- ============================================================
-- ÍNDICES
-- ============================================================

CREATE INDEX idx_ativos_empresa
    ON ativos(empresa_id);

CREATE INDEX idx_cotacoes_ativo
    ON cotacoes(ativo_id);

CREATE INDEX idx_cotacoes_data
    ON cotacoes(data);

CREATE INDEX idx_cotacoes_ativo_data
    ON cotacoes(ativo_id, data);

CREATE INDEX idx_fundamentos_empresa
    ON fundamentos(empresa_id);

CREATE INDEX idx_fundamentos_data
    ON fundamentos(data_referencia);

CREATE INDEX idx_dividendos_ativo
    ON dividendos(ativo_id);

CREATE INDEX idx_dividendos_data_pagamento
    ON dividendos(data_pagamento);

CREATE INDEX idx_macro_data
    ON indicadores_macro(data);


-- ============================================================
-- FINAL
-- ============================================================

-- Para verificar as tabelas criadas:
-- SELECT table_name
-- FROM information_schema.tables
-- WHERE table_schema = 'public'
-- ORDER BY table_name;

SELECT table_schema, table_name
FROM information_schema.tables
WHERE table_schema = 'public'
ORDER BY table_name;