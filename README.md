## SharesIQ

## 1. Visão Geral e Objetivos do Projeto

O **SharesIQ** é uma solução completa de **Business Intelligence (BI)** voltada para a integração, armazenamento analítico e visualização de dados históricos do mercado de capitais brasileiro. 

A solução integra dados de três fontes públicas e gratuitas de alta relevância:
1. **B3 (Brasil, Bolsa, Balcão):** Séries históricas anuais de cotações, volume e negócios (COTAHIST, mais de 10 anos de histórico — 2016 a 2026).
2. **CVM (Comissão de Valores Mobiliários):** Balanços patrimoniais e demonstrações de resultados (DFP e ITR) de companhias abertas.
3. **Banco Central do Brasil (BCB):** Indicadores macroeconômicos e monetários (taxa Selic, inflação IPCA, câmbio USD, atividade econômica IBC-Br, crédito e inadimplência via SGS e Portal de Dados Abertos).

O objetivo principal é permitir a análise temporal e multidimensional do comportamento do mercado e de seus fundamentos corporativos, subsidiando a tomada de decisão com métricas de retorno, risco, liquidez, múltiplos de avaliação e correlação macroeconômica.


---

## 2. Arquitetura da Solução

O fluxo da informação segue uma arquitetura moderna de BI e Data Warehousing:

```
[ Fontes de Dados Públicas ]
       │  B3 (COTAHIST) • CVM (DFP/ITR) • Banco Central (SGS/OData)
       ▼
[ Camada de Extração (ETL em Python) ]
       │  Coleta automatizada, download de arquivos compactados e consumo de APIs
       ▼
[ Camada de Transformação & Staging (PostgreSQL - public) ]
       │  Parsing posicional (245 bytes), limpeza, tipagem, filtros e integridade
       ▼
[ Data Warehouse Dimensional (PostgreSQL - dw) ]
       │  Esquema Estrela (Star Schema):
       │  • Dimensões: DIM_TEMPO, DIM_INDICADOR_ECONOMICO, DIM_EMPRESA, DIM_ATIVO, DIM_MERCADO
       │  • Fatos: FATO_INDICADOR_ECONOMICO, FATO_MERCADO_ACIONARIO
       ▼
[ Camada de Análise & Dashboards (BI) ]
          Streamlit / Plotly com 5 visões analíticas interativas
```

---

## 3. Tecnologias Empregadas

* **Linguagem:** Python 3.14+ (com isolamento via ambiente virtual `.venv`)
* **Banco de Dados & Data Warehouse:** PostgreSQL 18+
* **Driver de Banco:** `psycopg` 3.3+ (suporte assíncrono e binário)
* **Engenharia e Tratamento de Dados:** `pandas` e `numpy`
* **Visualização:** Streamlit e Plotly
* **Controle de Versão:** Git e GitHub (`main` e `develop`)

---

