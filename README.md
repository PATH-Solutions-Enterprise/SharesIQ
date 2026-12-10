# SharesIQ

> Plataforma de Engenharia de Dados, Data Warehouse e Business Intelligence para análise quantitativa e fundamentalista do mercado acionário brasileiro.

---

## 1. Visão Geral

O **SharesIQ** é uma plataforma analítica desenvolvida para integrar, armazenar e disponibilizar dados históricos e periódicos do mercado de capitais brasileiro.

A solução unifica três fontes de dados públicas e oficiais:
1. **B3 (Brasil, Bolsa, Balcão):** Séries históricas anuais e diárias de cotações, preço médio, títulos negociados, volume financeiro e negócios (`COTAHIST`, `2016` a `2026`).
2. **CVM (Comissão de Valores Mobiliários):** Cadastro oficial de companhias abertas (`cad_cia_aberta.csv`) e Demonstrações Financeiras Padronizadas (`DFP`, DRE, Balanço Patrimonial e DFC de `2016` a `2026`).
3. **Banco Central do Brasil (BCB):** Indicadores macroeconômicos e monetários via API pública do SGS (Meta Selic `#432`, IPCA `#433`, Câmbio PTAX `#1`, IBC-Br `#24363`, Saldo de Crédito `#20539` e Inadimplência `#21082`).

---

## 2. Arquitetura da Solução

```text
[ Fontes de Dados Públicas ]
       │  B3 (COTAHIST) • CVM (Cadastro/DFP) • Banco Central (API SGS)
       ▼
[ Camada de Extração & Transformação (ETL em Python) ]
       │  Parsing posicional/contábil, padronização monetária, expurgo de BDRs,
       │  conciliação de entidades (Ticker B3 <-> CNPJ CVM) e CSVs em data/processed/
       ▼
[ Camada Operacional / Staging (PostgreSQL - Schema public) ]
       │  empresas • ativos • cotacoes • fundamentos • dividendos • indicadores_macro
       ▼
[ Data Warehouse Dimensional (PostgreSQL - Schema dw) ]
       │  Esquema Estrela (Star Schema - Ralph Kimball):
       │  • Dimensões: dim_data, dim_setor, dim_empresa, dim_ativo
       │  • Fatos    : fact_mercado, fact_fundamentos, fact_macro, fact_dividendos
       ▼
[ Camada de Serviço & Visualização ]
          API REST em Python (/api/* e /api/dw/*) + Frontend Editorial (frontend/)
```

---

## 3. Perguntas Analíticas e KPIs

### Perguntas Analíticas
1. Quais empresas apresentaram o maior retorno acumulado em determinado período histórico?
2. Como o desempenho dos diferentes setores econômicos variou ao longo dos anos?
3. Quais empresas combinam simultaneamente crescimento de lucros contábeis, elevado ROE/ROIC e valorização em bolsa?
4. Como o comportamento das ações e dos setores variou sob diferentes ciclos de taxa Selic e inflação?
5. Como o volume financeiro e o número de negócios evoluíram entre os diferentes papéis e setores?
6. Como múltiplos e margens fundamentalistas diferem entre companhias concorrentes do mesmo setor?

### Principais Indicadores (KPIs)
* **Mercado & Liquidez:** Preços OHLC, Preço Médio, Retorno Acumulado (%), Volume Financeiro, Quantidade de Negócios e Títulos Negociados.
* **Fundamentos Contábeis (CVM):** Receita Líquida, EBIT, EBITDA, Lucro Líquido, Dívida Líquida, ROE (%), ROIC (%), Margem EBIT (%) e Margem Líquida (%).
* **Macroeconômicos (BCB):** Meta Selic (% a.a.), IPCA Mensal (%), Câmbio PTAX (R$/US$), IBC-Br, Saldo de Crédito Livre e Inadimplência (%).

---

## 3.1 Volumetria do Data Warehouse (PostgreSQL — Schema `dw`)

Contagem oficial de registros carregados no Esquema Estrela (`schema dw`) após execução completa do pipeline ETL (`2016–2026`):

| Camada | Tabela | Tipo | Registros | Descrição |
| :--- | :--- | :--- | ---: | :--- |
| Dimensão | `dw.dim_data` | `DIM` | **3.969** | Calendário dimensional diário (`2016-01-01` a `2026-11-12`) |
| Dimensão | `dw.dim_empresa` | `DIM` | **2.601** | Cadastro institucional de companhias abertas (CVM / B3) |
| Dimensão | `dw.dim_ativo` | `DIM` | **682** | Ações ON/PN e Units brasileiras negociadas na B3 (sem BDRs) |
| Dimensão | `dw.dim_setor` | `DIM` | **72** | Hierarquia setorial (`setor`, `subsetor`, `segmento`) |
| Fato | `dw.fact_mercado` | `FATO` | **860.764** | Cotações diárias OHLC, preço médio, volume, negócios e títulos (B3) |
| Fato | `dw.fact_fundamentos` | `FATO` | **6.915** | Demonstrações contábeis anuais DFP — DRE, Balanço e DFC (CVM) |
| Fato | `dw.fact_macro` | `FATO` | **3.969** | Séries macroeconômicas oficiais do Banco Central (API SGS) |
| Fato | `dw.fact_dividendos` | `FATO` | **0** | Estrutura dimensional preparada para eventos de proventos |
| **Total DW** | **4 Dimensões + 4 Fatos** | **Star Schema** | **878.972** | **Total consolidado nas tabelas base do `schema dw`** |

**Camada Analítica de BI (Materialized Views indexadas sobre `dw.fact_mercado`):**

| Objeto | Tipo | Registros | Finalidade |
| :--- | :--- | ---: | :--- |
| `dw.mv_mercado_anual` | Materialized View | **4.846** | Agregação anual por ativo (`2016–2026`) |
| `dw.mv_mercado_mensal` | Materialized View | **49.979** | Agregação mês a mês por ativo (`Jan–Dez`, `2016–2026`) |

---

## 4. Estrutura do Repositório

```text
SharesIQ/
├── api/                        # Camada de API REST & WSGI em Python
│   ├── rotas.py                # Endpoints operacionais (/api/*), analíticos (/api/dw/*) e OpenAPI 3.1
│   ├── serializadores.py       # Serialização JSON e cálculo de ROE, ROIC, Dívida Líquida e Margens
│   └── servidor.py             # Servidor HTTP multi-thread servindo a API e o frontend estático
├── data/                       # Armazenamento local do pipeline (ignorado no Git)
│   ├── raw/                    # Arquivos brutos originais (COTAHIST_*.ZIP, dfp_*.zip, bcb_sgs_series.json)
│   └── processed/              # CSVs tratados e relatórios de conciliação/validação
├── database/                   # Camada de banco relacional e staging (OLTP)
│   ├── conexao.py              # Fábrica de conexões PostgreSQL via python-dotenv
│   └── schema.sql              # DDL das tabelas operacionais (schema public)
├── dw/                         # Camada de Data Warehouse dimensional (OLAP)
│   └── schema_dw.sql           # DDL do Esquema Estrela (dimensões, fatos e índices no schema dw)
├── etl/                        # Scripts modulares do pipeline de ETL
│   ├── coletar_cotahist.py     # Extração das séries históricas anuais e diárias da B3
│   ├── parser_cotahist.py      # Parser posicional do layout oficial B3 (245 bytes)
│   ├── processar_cotahist.py   # Geração dos CSVs anuais de cotações em data/processed/
│   ├── coletar_bcb.py          # Extração janelada e transformação das 6 séries da API SGS/BCB
│   ├── processar_bcb.py        # Geração do CSV macro e carga em public.indicadores_macro / dw.fact_macro
│   ├── coletar_cvm.py          # Extração de cad_cia_aberta.csv e pacotes DFP anuais da CVM
│   ├── parser_cvm.py           # Parser contábil (DRE, BPA, BPP e DFC_MI) e ajuste de escala monetária
│   ├── processar_cvm.py        # Geração dos CSVs de fundamentos e carga em public / dw
│   ├── conciliador_b3_cvm.py   # Resolução de entidades (Ticker B3 <-> CNPJ CVM) e carga COPY em massa
│   ├── atualizar_diario.py     # Atualização incremental automatizada (B3 + BCB + DW)
│   └── validar_dw.py           # Auditoria e validação pós-carga do Data Warehouse
├── frontend/                   # Interface visual editorial e Design System do SharesIQ
├── repositories/               # Padrão Repository para persistência em lote e consultas OLTP/OLAP
├── docs/                       # Documentação de projeto e etapas acadêmicas
│   ├── ETAPA1.MD               # Definição de tema, bases e KPIs
│   ├── ETAPA2.MD               # Documentação completa do DW, transformações ETL e validação
│   └── GLOSSARIO_FINANCEIRO.md # Glossário técnico do mercado de capitais
├── tests/                      # Suíte de testes automatizados (unittest)
├── main.py                     # Orquestrador reexecutável completo do pipeline ETL + DW + Validação
└── requirements.txt            # Dependências Python do projeto
```

---

## 5. Guia de Instalação e Reexecução

### 5.1 Configuração do Ambiente
```powershell
git clone https://github.com/fabriheitor/SharesIQ.git
cd SharesIQ

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copie `.env.example` para `.env` e preencha os dados da sua instância PostgreSQL (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`). Inicialize o schema operacional executando `database/schema.sql` (o `schema dw` é criado e validado automaticamente pelo pipeline a partir de `dw/schema_dw.sql`).

### 5.2 Execução Reexecutável do Pipeline ETL e Data Warehouse
```powershell
# Pipeline completo de ponta a ponta (BCB + CVM + 11 anos B3 + Sincronização DW + Validação)
.\.venv\Scripts\python.exe main.py

# Modo rápido de demonstração (~15s usando cache bruto + últimos 2 anos B3 + Validação)
.\.venv\Scripts\python.exe main.py --demo

# Executar apenas o laudo de validação pós-carga do Data Warehouse
.\.venv\Scripts\python.exe -m etl.validar_dw
```

### 5.3 Execução por Módulo Individual e Servidor API REST
```powershell
# Executar módulos de ETL individualmente
.\.venv\Scripts\python.exe -m etl.processar_bcb
.\.venv\Scripts\python.exe -m etl.processar_cvm
.\.venv\Scripts\python.exe -m etl.conciliador_b3_cvm

# Iniciar servidor da API REST + Frontend em http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m api.servidor --host 127.0.0.1 --porta 8000

# Rodar suíte de testes automatizados
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Consulte **[docs/ETAPA2.MD](docs/ETAPA2.MD)** para o registro detalhado de todas as transformações, regras de limpeza e laudo de validação do Data Warehouse.
