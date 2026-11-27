# Etapa 2 — Implementação do Data Warehouse e Pipeline de ETL

Este documento registra a arquitetura de armazenamento multidimensional, os processos de **ETL (*Extract, Transform and Load*)** em Python, as regras de transformação, padronização, integração de fontes, tratamento de inconsistências/duplicidades e a validação pós-carga implementados no **SharesIQ**.

---

## 1. Arquitetura de Armazenamento Multidimensional

O ambiente de dados foi implementado em **PostgreSQL 18+** utilizando separação física e lógica em dois *schemas* dentro do banco `sharesiq`:

1. **Camada Operacional / Staging (`schema public` — [database/schema.sql](../database/schema.sql)):**
   Recebe os dados normalizados e higienizados provenientes das rotinas de ETL (`empresas`, `ativos`, `cotacoes`, `fundamentos`, `dividendos` e `indicadores_macro`), garantindo integridade transacional e escrita idempotente.
2. **Camada Analítica / Data Warehouse (`schema dw` — [dw/schema_dw.sql](../dw/schema_dw.sql)):**
   Modelada em **Esquema Estrela (*Star Schema* — metodologia Ralph Kimball)** com índices analíticos voltados para consultas OLAP multidimensionais por tempo, ativo, companhia e setor econômico.

### 1.1 Tabelas Dimensão (`dw.dim_*`)
* **`dw.dim_data`:** Calendário diário com chave substituta inteira `data_id` no formato `YYYYMMDD` (ex.: `20241231`), atributos hierárquicos (`ano`, `trimestre`, `nome_trimestre`, `mes`, `nome_mes`, `ano_mes`, `dia`, `dia_semana`, `nome_dia_semana`) e indicadores booleanos (`eh_dia_util`, `eh_fim_semana`).
* **`dw.dim_setor`:** Hierarquia setorial (`setor`, `subsetor`, `segmento`) com restrição de unicidade composta.
* **`dw.dim_empresa`:** Cadastro institucional das companhias (`empresa_id`, `cnpj`, `nome_razao_social`, `nome_pregao`, `setor_id`).
* **`dw.dim_ativo`:** Instrumentos listados na bolsa (`ativo_id`, `empresa_id`, `ticker`, `codigo_isin`, `tipo_ativo`, `mercado`, `esta_ativo`).

### 1.2 Tabelas Fato (`dw.fact_*`)
* **`dw.fact_mercado`:** Granularidade diária por papel-pregão (`ativo_id`, `data_id`), contendo `preco_abertura`, `preco_maximo`, `preco_minimo`, `preco_fechamento`, `preco_medio`, `volume_financeiro`, `quantidade_negocios` e `quantidade_titulos_negociados`.
* **`dw.fact_fundamentos`:** Granularidade periódica por empresa e data de encerramento contábil (`empresa_id`, `data_id`), contendo `receita_liquida`, `lucro_liquido`, `ebit`, `ebitda`, `ativo_total`, `passivo_total`, `patrimonio_liquido`, `divida_bruta` e `caixa_equivalentes`.
* **`dw.fact_macro`:** Granularidade diária/mensal ligada a `dim_data` (`data_id`), contendo `selic_meta`, `ipca_mensal`, `taxa_cambio_dolar`, `indice_ibc_br`, `saldo_credito_total` e `taxa_inadimplencia`.
* **`dw.fact_dividendos`:** Estrutura dimensional para eventos corporativos de proventos por ação (`data_com_id`, `data_pagamento_id`, `ativo_id`, `empresa_id`, `tipo_provento`, `valor_por_acao`).

---

## 2. Extração dos Dados das Fontes Selecionadas (Extract)

O pipeline extrai mais de **10 anos de histórico (`2016` a `2026`)** de três fontes públicas oficiais, salvando cópias brutas auditáveis em `data/raw/` utilizando escrita atômica via arquivos temporários `.part`:

1. **B3 — Série Histórica COTAHIST ([etl/coletar_cotahist.py](../etl/coletar_cotahist.py)):**
   * Baixa os pacotes anuais `COTAHIST_A{ano}.ZIP` (e boletins diários `COTAHIST_D{ddmmaaaa}.ZIP` para atualizações incrementais) via streaming HTTP.
2. **CVM — Portal de Dados Abertos ([etl/coletar_cvm.py](../etl/coletar_cvm.py)):**
   * Baixa o cadastro geral de companhias abertas (`cad_cia_aberta.csv`) e os pacotes anuais de Demonstrações Financeiras Padronizadas (`dfp_cia_aberta_{ano}.zip` de `2016` a `2026`).
3. **Banco Central do Brasil — API Pública do SGS ([etl/coletar_bcb.py](../etl/coletar_bcb.py)):**
   * Consome em JSON as 6 séries oficiais: Meta Selic (`#432`), IPCA mensal (`#433`), Dólar PTAX Venda (`#1`), IBC-Br dessazonalizado (`#24363`), Saldo de Crédito Livre (`#20539`) e Taxa de Inadimplência (`#21082`).
   * Divide automaticamente períodos longos em sub-janelas de até `1.800` dias (~4,9 anos) para respeitar o limite máximo de 10 anos por requisição imposto pela API do BCB em séries diárias, gerando o snapshot `data/raw/bcb_sgs_series.json`.

---

## 3. Registro das Principais Transformações Realizadas (Transform)

A tabela abaixo documenta todas as transformações, conversões e regras de negócio aplicadas antes da carga no Data Warehouse:

| Fonte | Módulo Python | Transformação / Padronização Aplicada | Motivação Técnica |
| :--- | :--- | :--- | :--- |
| **B3** | [etl/parser_cotahist.py](../etl/parser_cotahist.py) | Decodificação `ISO-8859-1` (`latin-1`) de registros posicionais de 245 bytes (`TIPREG = '01'`) e conversão de preços inteiros por `Decimal(bruto) / 100`. | No layout COTAHIST os preços vêm sem separador decimal (2 casas implícitas). |
| **B3** | [etl/conciliador_b3_cvm.py](../etl/conciliador_b3_cvm.py) | Ajuste de preços (`abertura`, `maxima`, `minima`, `fechamento`, `medio`) dividindo pelo `fator_cotacao` (`FATCOT`) e descarte de registros administrativos com `fechamento <= 0` (ex.: `BGIP4` em `2021-05-18` e lote por milhão `VSPT3` em `2016-11-21`). | Corrige papéis cotados em lotes de milhar e impede distorções matemáticas (divisão por zero em retornos). |
| **B3** | [etl/conciliador_b3_cvm.py](../etl/conciliador_b3_cvm.py) | Filtro de mercado à vista (`TPMERC = '010'`, `CODBDI = '02'`) combinado com [`eh_acao_brasileira()`](../etl/conciliador_b3_cvm.py), expurgando `1.102` BDRs estrangeiros (`DR1/DR2/DR3/DRN`, ISIN `BDR` e sufixos `32/33/34/35/39`) e mercado fracionário (`020`). | Mantém apenas ações ordinárias, preferenciais e *units* de companhias brasileiras (`682` ativos), evitando distorções de liquidez e falsos vínculos societários. |
| **CVM** | [etl/parser_cvm.py](../etl/parser_cvm.py) | Filtragem exclusiva de `ORDEM_EXERC == 'ÚLTIMO'`, priorizando demonstrações consolidadas (`*_con_*`) com *fallback* automático para individuais (`*_ind_*`). | Elimina linhas duplicadas de exercícios comparativos anteriores (`PENÚLTIMO`) presentes no mesmo CSV. |
| **CVM** | [etl/parser_cvm.py](../etl/parser_cvm.py) | Normalização monetária pela coluna `ESCALA_MOEDA`: multiplicação por `1.000` quando `ESCALA_MOEDA == 'MIL'`. | Padroniza todos os balanços em Reais (`R$` absolutos) com precisão `NUMERIC(22, 2)`. |
| **CVM** | [etl/parser_cvm.py](../etl/parser_cvm.py) | Mapeamento contábil do plano de contas CVM (`CD_CONTA`): `3.01` → Receita; `3.05` → EBIT; `3.11` (fallback `3.09`/`3.13`) → Lucro Líquido; `1` → Ativo Total; `1.01.01 + 1.01.02` → Caixa; `2.01 + 2.02` (ou `2 - 2.03`) → Passivo Total; `2.03` → Patrimônio Líquido; `2.01.04 + 2.02.01` → Dívida Bruta; `EBIT + |6.01.01.* Deprec./Amort.|` → EBITDA. | Converte milhares de linhas verticais de contas contábeis em um registro analítico horizontal por `(empresa, data_referencia)`. |
| **BCB** | [etl/coletar_bcb.py](../etl/coletar_bcb.py) | Conversão de datas `DD/MM/YYYY` para ISO `YYYY-MM-DD`, substituição de vírgula decimal para `Decimal` e *pivot* alinhando as 6 séries diárias e mensais na mesma chave temporal. | Unifica indicadores de periodicidades distintas (Selic/Dólar diários vs. IPCA/IBC-Br/Crédito mensais) em uma única tabela fato. |
| **DW** | [repositories/dw_repository.py](../repositories/dw_repository.py) | Geração automática da chave `data_id` (`YYYYMMDD`) e atributos derivados de calendário em `dw.dim_data` para todas as datas presentes em mercado, fundamentos e macro. | Garante integridade referencial total nas junções *Star Schema*. |

Todos os dados transformados também são materializados em CSVs padronizados (`UTF-8-SIG`, delimitador `;`) na pasta `data/processed/` (`cotacoes_COTAHIST_A*.csv`, `empresas_cvm.csv`, `fundamentos_cvm.csv`, `indicadores_macro_bcb.csv` e `conciliacao_b3_cvm.csv`).

---

## 4. Integração das Fontes e Tratamento de Inconsistências / Duplicidades

### 4.1 Conciliação de Entidades B3 ↔ CVM ([etl/conciliador_b3_cvm.py](../etl/conciliador_b3_cvm.py))
Como os arquivos `COTAHIST` da B3 trazem apenas o ticker e um nome resumido truncado em 12 caracteres (`NOMRES`, sem CNPJ) e os arquivos da CVM trazem o CNPJ e a Razão Social (sem ticker), a classe `ConciliadorB3CVM` integra as duas fontes em camadas:
1. Mapeamento determinístico de radicais para emissores cujas marcas comerciais diferem da razão social (ex.: `ASAI` → *Sendas Distribuidora*, `CRFB` → *Atacadão*, `TAEE` → *Transmissora Aliança*, `BBAS` → *Banco do Brasil*).
2. Casamento normalizado sem acentos/stopwords corporativas contra o `DENOM_COMERC` (Nome de Pregão) e a `DENOM_SOCIAL` do cadastro CVM, priorizando companhias com `SIT = 'ATIVO'` e balanços publicados em `public.fundamentos`.
* **Resultado obtido:** **92,23%** dos ativos de ações brasileiras na carga inicial (`629` de `682` tickers, representando **356 companhias abertas com dados simultâneos nas 3 bases: B3, CVM e BCB**) vinculados diretamente ao CNPJ oficial da CVM.

### 4.2 Tratamento de Valores Ausentes e Duplicidades
* **Idempotência de Escrita (*Upsert*):** Todas as cargas utilizam `INSERT ... ON CONFLICT DO UPDATE` nas chaves naturais (`(ativo_id, data)`, `(empresa_id, data_referencia)`, `(data)` e `(cnpj)`), permitindo reexecutar qualquer etapa quantas vezes for necessário sem gerar linhas duplicadas.
* **Deduplicação em Staging (`SELECT DISTINCT ON`):** Na carga em massa via `COPY` para `public.cotacoes` ([repositories/cotacao_repository.py](../repositories/cotacao_repository.py)), uma tabela temporária `ON COMMIT DROP` aplica `SELECT DISTINCT ON (ativo_id, data)` antes do `UPSERT`.
* **Preservação contra Sobrescrita Nula (`COALESCE`):** Em séries macroeconômicas e fundamentos, atualizações parciais usam `COALESCE(EXCLUDED.campo, tabela.campo)`, impedindo que uma coleta incremental apague observações já gravadas.
* **Deduplicação Cadastral CVM:** Quando um mesmo CNPJ aparece mais de uma vez no histórico da CVM, `ler_cadastro_cvm()` prioriza o registro com `SIT == 'ATIVO'`.

---

## 5. Carga no Data Warehouse e Validação Pós-Carga

* **Carga em Alta Velocidade:** As cotações históricas utilizam o protocolo binário/texto `COPY ... FROM STDIN` do PostgreSQL (`psycopg` 3) seguido de sincronização set-based em SQL puro ([`sincronizar_dw_incremental`](../repositories/dw_repository.py)).
* **Auditoria Automatizada ([etl/validar_dw.py](../etl/validar_dw.py)):** Verifica paridade `public == dw`, unicidade de grão (zero duplicatas), domínio de preços OHLCV + preço médio/títulos negociados, pureza do universo de ações (zero BDRs) e cobertura integrada entre as 3 bases, salvando o laudo em `data/processed/relatorio_validacao_dw.json`.

### Volumetria Validada no Data Warehouse (`schema dw`)
* `dw.dim_empresa`: **2.601** companhias
* `dw.dim_ativo`: **682** ações e *units* brasileiras
* `dw.dim_setor`: **72** setores econômicos
* `dw.dim_data`: **3.969** datas (`2016-01-01` a `2026-11-12`)
* `dw.fact_mercado`: **860.764** registros diários de mercado validados (B3)
* `dw.fact_fundamentos`: **6.915** demonstrações financeiras anuais consolidadas (CVM)
* `dw.fact_macro`: **3.969** registros macroeconômicos (Banco Central)
* **Interseção Completa (B3 + CVM + BCB):** **356 empresas** (**560 tickers**)

---

## 6. Como Reexecutar e Demonstrar o Processo Completo

Todo o pipeline é **100% reexecutável** a partir do ponto de entrada unificado [main.py](../main.py):

```powershell
# 1. Demonstração rápida (usa os arquivos locais, reprocessa BCB + CVM + últimos 2 anos B3, sincroniza DW e valida em ~15s)
.\.venv\Scripts\python.exe main.py --demo

# 2. Execução completa de ponta a ponta (10 anos: BCB + CVM + 11 arquivos anuais B3 + DW + validação)
.\.venv\Scripts\python.exe main.py

# 3. Executar exclusivamente o laudo de validação pós-carga do Data Warehouse
.\.venv\Scripts\python.exe -m etl.validar_dw
```
