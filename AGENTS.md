# SharesIQ — Regras do Projeto (AGENTS.md)

## Diretriz de Frontend (Prioritária e Exclusiva)

Para qualquer tarefa de **frontend, UI, web design, páginas públicas, dashboards, painéis analíticos ou telas de aplicação** no projeto **SharesIQ**, você **DEVE OBRIGATORIAMENTE** utilizar a skill **`design-taste-frontend`** (*tasteskill v2*) como a **única e prioritária** referência e fluxo de trabalho.

### Regras Obrigatórias:
1. **Exclusividade de Skill Frontend:**
   - Use **exclusivamente** a skill `design-taste-frontend` (`~/.gemini/config/skills/design-taste-frontend/SKILL.md` ou `.agents/skills/design-taste-frontend/SKILL.md`).
   - **NÃO** utilize outras skills genéricas de frontend/UI (como `modern-web-guidance`, `generative_ui` ou estilos padrão de IA) para construir, estilizar, redesenhar ou revisar interfaces do SharesIQ.
2. **Leitura Prévia Obrigatória:**
   - Antes de iniciar qualquer código de interface, leia o `SKILL.md` da `design-taste-frontend`.
   - Quando a tarefa envolver telas de aplicação (dashboards, views analíticas, tabelas financeiras, filtros, configurações), leia integralmente `references/app-screens.md` e siga o fluxo `--app` (`draw.mjs --app` e `inspect.mjs --app`).
   - Quando a tarefa envolver landing pages ou páginas institucionais/produto, siga o fluxo completo de páginas (`draw.mjs`, `lint.mjs`, `inspect.mjs`).
3. **Execução Rigorosa do Gate e House Rules:**
   - Utilize os ativos base da skill (`assets/app.css`, `assets/base.css`, `assets/charts.js`) conforme aplicável.
   - Passe sempre pelo gate de validação (`scripts/lint.mjs` e `scripts/inspect.mjs`) garantindo **0 FAIL** antes de concluir qualquer entrega de frontend.

