# SharesIQ

> Plataforma de Engenharia de Dados, Data Warehouse e Business Intelligence para análise quantitativa e fundamentalista do mercado acionário brasileiro.

---

## 1. Visão Geral

O **SharesIQ** é uma plataforma analítica desenvolvida para integrar, armazenar e disponibilizar dados históricos e periódicos do mercado de capitais brasileiro. 

A solução unifica três fontes de dados públicas e oficiais:
1. **B3 (Brasil, Bolsa, Balcão):** Séries históricas anuais de cotações, volume e negócios (COTAHIST, mais de 10 anos de histórico — 2016 a 2026).
2. **CVM (Comissão de Valores Mobiliários):** Balanços patrimoniais e demonstrações de resultados (DFP e ITR) de companhias abertas.
3. **Banco Central do Brasil (BCB):** Indicadores macroeconômicos e monetários (taxa Selic, inflação IPCA, câmbio USD, atividade econômica IBC-Br, crédito e inadimplência via SGS e Portal de Dados Abertos).

O objetivo é permitir a análise temporal e multidimensional do comportamento do mercado e de seus fundamentos corporativos, subsidiando análises comparativas de retorno, risco, liquidez, múltiplos de avaliação e correlação macroeconômica, sem emitir recomendações automatizadas de investimento.

---

## 2. Arquitetura da Solução

O fluxo da informação segue uma arquitetura moderna de BI e Data Warehousing:

```text
[ Fontes de Dados Públicas ]
       │  B3 (COTAHIST) • CVM (DFP/ITR) • Banco Central (SGS/OData)
       ▼
[ Camada de Extração (ETL em Python) ]
       │  Coleta automatizada, download de arquivos compactados e consumo de APIs
       ▼
[ Camada Operacional / Staging (PostgreSQL - Schema public) ]
       │  Parsing posicional (245 bytes), limpeza, tipagem, filtros e integridade
       ▼
[ Data Warehouse Dimensional (PostgreSQL - Schema dw) ]
       │  Esquema Estrela (Star Schema):
       │  • Dimensões: DIM_TEMPO, DIM_INDICADOR_ECONOMICO, DIM_EMPRESA, DIM_ATIVO, DIM_MERCADO
       │  • Fatos: FATO_INDICADOR_ECONOMICO, FATO_MERCADO_ACIONARIO
       ▼
[ Camada de Análise & Dashboards (BI) ]
          Visualizações analíticas interativas (Streamlit / Plotly)
```

---

## 3. Perguntas Analíticas e KPIs

### Perguntas Analíticas
1. Quais empresas apresentaram o maior retorno acumulado em determinado período histórico?
2. Como o desempenho dos diferentes setores econômicos (Financeiro, Consumo, Materiais Básicos, etc.) variou ao longo dos anos?
3. Quais empresas combinam simultaneamente crescimento de lucros contábeis, elevado ROE e valorização em bolsa?
4. Como o comportamento das ações e dos setores variou sob diferentes ciclos de taxa Selic e inflação?
5. Quais empresas mantiveram maior consistência e retorno em dividendos (*Dividend Yield*)?
6. Como o volume financeiro e o número de negócios evoluíram entre os diferentes papéis e setores?
7. Como múltiplos fundamentalistas (P/L e P/VP) diferem entre companhias concorrentes do mesmo subsetor?

### Principais Indicadores (KPIs)
* **Mercado & Risco:** Retorno Acumulado (%), Retorno Médio Diário (%), Volatilidade Anualizada ($\sigma \times \sqrt{252}$), Volume Financeiro Negociado e Quantidade de Negócios.
* **Fundamentos Contábeis:** P/L (Preço / Lucro), P/VP (Preço / Valor Patrimonial), ROE (Return on Equity), ROIC, Margem Líquida.
* **Proventos:** Dividend Yield (DY 12M) e Total de Proventos por Ação.
* **Macroeconômicos:** Taxa Meta Selic (% a.a.), IPCA Acumulado 12M (%) e Taxa de Câmbio PTAX (USD/BRL).

---

## 4. Estrutura do Repositório

```text
SharesIQ/
├── data/                       # Armazenamento de dados do pipeline
│   ├── raw/                    # Arquivos brutos baixados (COTAHIST_A*.ZIP)
│   └── processed/              # Dados tratados e padronizados em CSV (cotacoes_COTAHIST_A*.csv)
├── database/                   # Camada de banco relacional e staging
│   ├── conexao.py              # Fábrica de conexões PostgreSQL via python-dotenv
│   └── schema.sql              # DDL das tabelas operacionais e integradas
├── dw/                         # Camada de Data Warehouse dimensional
│   └── schema_dw.sql           # DDL do Esquema Estrela (dimensões e fatos)
├── etl/                        # Scripts do pipeline de ETL
│   ├── coletar_cotahist.py     # Download automatizado das séries históricas da B3
│   ├── parser_cotahist.py      # Parser posicional do layout oficial B3 (245 bytes)
│   ├── processar_cotahist.py   # Geração dos CSVs tratados em data/processed/
│   └── atualizar_diario.py     # Orquestrador de atualização diária incremental
├── repositories/               # Padrão Repository para persistência e consultas
│   ├── ativo_repository.py
│   ├── cotacao_repository.py
│   ├── dw_repository.py
│   ├── empresa_repository.py
│   ├── fundamento_repository.py
│   ├── dividendo_repository.py
│   └── indicador_macro_repository.py
├── dashboards/                 # Aplicativos e visões interativas de BI
├── docs/                       # Documentação técnica e glossário financeiro
│   └── GLOSSARIO_FINANCEIRO.md # Glossário dos conceitos de mercado de capitais
├── presentations/              # Apresentações e relatórios executivos do projeto
├── references/                 # Manuais, layouts oficiais da B3 e referências técnicas
├── tests/                      # Suíte de testes automatizados
├── main.py                     # Ponto de entrada e testes de integração
├── requirements.txt            # Dependências Python do projeto
└── README.md                   # Documentação principal
```

---

## 5. Tecnologias Empregadas

* **Linguagem:** Python 3.14+ (com isolamento via `.venv`)
* **Banco de Dados & Data Warehouse:** PostgreSQL 18+
* **Driver de Banco:** `psycopg` 3.3+ (suporte a cursores binários e streaming)
* **Tratamento e Análise:** `pandas` e `numpy`
* **Visualização:** Streamlit e Plotly
* **Controle de Versão:** Git, GitHub e GitHub Actions (`main` e `develop`)

---

## 6. Guia de Instalação e Execução

### 6.1 Pré-requisitos
* Python 3.12+ (recomendado Python 3.14)
* PostgreSQL 16+ instalado e em execução
* Git

### 6.2 Configuração do Ambiente
```bash
# Clonar o repositório
git clone https://github.com/fabriheitor/SharesIQ.git
cd SharesIQ

# Criar e ativar o ambiente virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows (PowerShell)
# source .venv/bin/activate    # Linux/macOS

# Instalar dependências
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 6.3 Configuração de Credenciais
Copie o arquivo de exemplo `.env.example` para `.env` e configure as credenciais do seu PostgreSQL:

```bash
cp .env.example .env
```

Edite o `.env`:
```ini
DB_HOST=localhost
DB_PORT=5432
DB_NAME=sharesiq
DB_USER=postgres
DB_PASSWORD=sua_senha
```

### 6.4 Inicialização das Tabelas no PostgreSQL
1. **Camada Operacional / Staging:** Execute o script `database/schema.sql`
2. **Camada Dimensional (Data Warehouse):** Execute o script `dw/schema_dw.sql`

### 6.5 Execução do Pipeline de Dados
Para baixar as séries históricas da B3 (10 anos) em `data/raw/`:
```bash
python -m etl.coletar_cotahist --anos 10 --destino ./data/raw
```

Para processar todos os arquivos brutos e gerar os CSVs tratados em `data/processed/`:
```bash
python -m etl.processar_cotahist
```

Para executar a atualização incremental diária (B3 + Banco Central + Data Warehouse):
```bash
python -m etl.atualizar_diario
```
