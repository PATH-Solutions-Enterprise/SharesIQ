# SharesIQ — Identidade Visual, Arquitetura de Experiência & Design System

Este diretório (`frontend/`) consolida a **Landing Page oficial** e os ativos visuais, tokens, pranchas documentais e especificações de Design System do **SharesIQ** — plataforma de inteligência financeira voltada à análise do mercado acionário brasileiro integrando **B3**, **CVM** e **Banco Central do Brasil (BCB)**.

---

## 1. Estrutura do Diretório `frontend/`

- [`index.html`](file:///c:/Projetos/SharesIQ/frontend/index.html) — Landing Page completa construída sobre a direção `editorial-report` (*"The printed annual"*) combinada a fragmentos de aplicação `achromatic-ledger` (`[data-ui]`).
- [`assets/styles.css`](file:///c:/Projetos/SharesIQ/frontend/assets/styles.css) — Tokens CSS oficiais (`:root`), sistema tipográfico de 6 degraus, grid editorial na linha de `42%` e componentes `[data-ui]`.
- [`assets/main.js`](file:///c:/Projetos/SharesIQ/frontend/assets/main.js) — Orquestração interativa do **Decompositor B3 × CVM × BCB**, conciliação ao vivo de demonstrações CVM, cópia de queries SQL/ETL e coreografia de movimento.
- [`assets/charts.js`](file:///c:/Projetos/SharesIQ/frontend/assets/charts.js) — Motor de gráficos SVG sem dependências (`Charts.line`, `Charts.bullet`, `Charts.diverging`, `Charts.bars`).
- `assets/media/` — Pranchas arquitetônicas/documentais (`.jpg`) e loop de vídeo da fita de conciliação (`b3-tape-loop.webm` + `b3-tape-poster.jpg`).
- [`.taste-skill/direction.json`](file:///c:/Projetos/SharesIQ/frontend/.taste-skill/direction.json) — Direção sorteada (`editorial-report`, seed `1616678763`) e relatórios de inspeção visual.
- [`.taste-skill/app/direction.json`](file:///c:/Projetos/SharesIQ/frontend/.taste-skill/app/direction.json) — Direção de telas de aplicação (`achromatic-ledger`, seed `1022244484`).

---

## 2. Paleta de Cores Oficial (Mandato Zero Azul)

### Superfícies & Contraste Principal
| Token CSS | Nome | HEX | Papel Visual | Contraste c/ `#000000` |
| :--- | :--- | :--- | :--- | :--- |
| `--bg` / `--ground` | **Cream** | `#FFFAE8` | Fundo principal da página e células base | **20,1 : 1** (AAA) |
| `--surface` | **Warm Paper** | `#F7F0D8` | Superfície elevada 1 (painéis, cabeçalhos, blocos) | **18,5 : 1** (AAA) |
| `--raised` | **Pressed Vellum** | `#EDE3C4` | Superfície elevada 2 (estados ativos, badges neutros) | **16,5 : 1** (AAA) |
| `--text` / `--ink` | **Black** | `#000000` | Tipografia principal, ações primárias e eixos | — |

### Cores Complementares & Séries de Dados
| Token CSS | Nome | HEX | Função |
| :--- | :--- | :--- | :--- |
| `--sorrell` / `--chart-2` | **Sorrell Brown** | `#99775C` | Cor de assinatura, série de referência macro (Selic/CDI) e rodapé |
| `--turquoise` / `--chart-1` | **Turquoise** | `#00D6B5` | Série principal de dados (ativo analisado) e destaque de ação |
| `--coral` / `--chart-3` | **Coral** | `#FF765E` | Série secundária, drawdown e contraponto analítico |
| `--yellow` / `--chart-4` | **Yellow** | `#E8BD45` | Marcadores de eventos (reuniões COPOM, reapresentações CVM) |

### Cores Semânticas Financeiras (Codificação Tripla WCAG 2.2 AA)
Toda variação financeira utiliza **Codificação Tripla** (Seta direcional `▲`/`▼`/`◆` + Sinal explícito `+`/`−` + Cor semântica calibrada para fundo creme):
- **Positivo (`--positive`):** Texto `#085E4D` (contraste `7,1:1`), fundo badge `#D9F5EE`, tinta `#04382E`.
- **Negativo (`--negative`):** Texto `#A1230E` (contraste `6,8:1`), fundo badge `#FCE4DF`, tinta `#631407`.
- **Alerta (`--warning`):** Texto `#6E4D00` (contraste `6,9:1`), fundo badge `#FBF0C4`, tinta `#473200`.

---

## 3. Sistema Tipográfico (Escala Estrita de 6 Degraus)

1. **Display Editorial (`--font-display`):** `Instrument Serif` — Títulos institucionais, cabeçalhos de capítulo e linha de contato.
2. **Interface & Leitura (`--font-sans`):** `Plus Jakarta Sans` — Navegação, parágrafos analíticos, tabelas e controles.
3. **Cotações, Tickers & Código (`--font-mono`):** `JetBrains Mono` (`tabular-nums`, restrita a `<code>`, `<pre>`, `<kbd>`, `<samp>`).

| Degrau | Tamanho Desktop | Tamanho Mobile | Aplicação |
| :--- | :--- | :--- | :--- |
| **Display Contato** | `88px` | `40px` | Link de contato principal no rodapé |
| **Hero Display (`h1`)** | `68px` | `40px` | Manchete principal do quadro 2×2 |
| **Cabeçalho de Seção (`h2`)** | `40px` | `32px` | Títulos das seções editoriais (máx. 2 linhas) |
| **Lead / Statement / KPI** | `22px` | `22px` | Parágrafos de abertura, declarações e números-chave |
| **Corpo (`body`)** | `16px` | `16px` | Texto corrido e subtítulos explicativos |
| **Nota / Tabela / UI** | `14px` | `14px` | Navegação, tabelas, metadados, SQL e controles (nada abaixo de `13px`) |

