# Glossário Financeiro

> Conceitos financeiros utilizados no desenvolvimento do SAD
> para análise do mercado acionário brasileiro.

## 1. Mercado Financeiro

### 1.1 Mercado Acionário

### Conceito

O **mercado acionário** é o segmento do mercado financeiro em que são negociadas **ações**, que representam uma parcela do capital de uma empresa.

Quando uma empresa disponibiliza ações para negociação, investidores podem comprar e vender essas ações. O preço de uma ação varia ao longo do tempo de acordo com as condições do mercado, como oferta e demanda, expectativas sobre a empresa, resultados financeiros, cenário econômico e outros fatores.

No Brasil, a negociação de ações ocorre principalmente na **B3 (Brasil, Bolsa, Balcão)**.

### Exemplo

Imagine uma empresa fictícia chamada **Empresa X**, cujo capital foi dividido em 1 milhão de ações.

Se uma pessoa possui 10 mil dessas ações, ela possui uma pequena participação na empresa.

Se cada ação estiver sendo negociada por R$ 20, o valor de mercado dessa posição será:

**10.000 × R$ 20 = R$ 200.000**

### Termos relacionados

* **Ação:** unidade que representa uma parcela do capital de uma empresa.
* **Ticker:** código utilizado para identificar um ativo na bolsa.
* **Cotação:** preço pelo qual o ativo está sendo negociado.
* **B3:** infraestrutura do mercado organizado de capitais brasileiro.
* **Investidor:** pessoa ou instituição que compra e vende ativos financeiros.
* **Liquidez:** facilidade com que um ativo pode ser comprado ou vendido sem causar grande impacto em seu preço.

### Relação com o projeto

No SAD, o mercado acionário é o **domínio do problema** que será analisado.

Os dados históricos de ações serão utilizados para calcular e comparar características dos ativos, como:

* retorno;
* volatilidade;
* risco;
* liquidez;
* dividendos;
* indicadores fundamentalistas;
* comportamento histórico.

O sistema utilizará essas informações para **apoiar a análise do usuário**, permitindo que ele compare os ativos segundo critérios definidos no sistema.

### Limitações / cuidados

O comportamento histórico de uma ação não garante que o mesmo comportamento ocorrerá no futuro.

Além disso, uma análise baseada somente na cotação pode ignorar informações importantes, como resultados financeiros da empresa, distribuição de proventos, eventos corporativos e mudanças no cenário econômico.
