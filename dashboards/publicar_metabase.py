r"""
dashboards/publicar_metabase.py

Publica automaticamente todos os dashboards do SharesIQ (5 painéis cruzados +
Simulador de Investimento com taxas B3, IR e IPCA) cobrindo o histórico completo
de 2016 a 2026 no Metabase local (http://localhost:3000), com filtros nativos
de Ano Início, Ano Fim e Ticker no topo do dashboard.

Uso:
    .\.venv\Scripts\python.exe -m dashboards.publicar_metabase
    .\.venv\Scripts\python.exe -m dashboards.publicar_metabase --email seu@email.com --senha suasenha
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import urllib.error
import urllib.request


def _tag_num(nome: str, label: str, padrao: int) -> dict:
    return {
        "id": f"tag-{nome}",
        "name": nome,
        "display-name": label,
        "type": "number",
        "required": True,
        "default": str(padrao),
    }


def _tag_text(nome: str, label: str, padrao: str) -> dict:
    return {
        "id": f"tag-{nome}",
        "name": nome,
        "display-name": label,
        "type": "text",
        "required": True,
        "default": padrao,
    }


def _tag_date(nome: str, label: str, padrao: str) -> dict:
    return {
        "id": f"tag-{nome}",
        "name": nome,
        "display-name": label,
        "type": "date",
        "required": True,
        "default": padrao,
    }


CARDS_SHARESIQ = [
    {
        "nome": "D1A · Volume Financeiro & Retorno Mensal B3 (2016–2026 · R$ bi)",
        "display": "bar",
        "col": 0, "row": 0, "size_x": 12, "size_y": 7,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
SELECT
    ano_mes AS periodo,
    ROUND(SUM(volume_financeiro_mes) / 1e9, 2) AS volume_bi_brl,
    ROUND(AVG(retorno_mensal_pct) FILTER (
        WHERE pregoes >= 5 AND retorno_mensal_pct BETWEEN -70 AND 150
    ), 2) AS retorno_medio_pct
FROM dw.vw_mercado_mensal
WHERE ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
GROUP BY ano_mes
ORDER BY ano_mes ASC;
""".strip(),
    },
    {
        "nome": "D2 · Ciclos Macro (Selic & IPCA) vs. Retorno B3 (2016–2026)",
        "display": "line",
        "col": 12, "row": 0, "size_x": 12, "size_y": 7,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
SELECT
    mac.ano_mes AS periodo,
    ROUND(AVG(m.retorno_mensal_pct) FILTER (
        WHERE m.pregoes >= 5 AND m.retorno_mensal_pct BETWEEN -70 AND 150
    ), 2) AS retorno_b3_pct,
    mac.selic_media_pct AS selic_pct,
    mac.ipca_mensal_pct AS ipca_pct
FROM dw.vw_macro_mensal mac
LEFT JOIN dw.vw_mercado_mensal m
       ON m.ano = mac.ano AND m.mes = mac.mes
WHERE mac.ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
GROUP BY mac.ano_mes, mac.selic_media_pct, mac.ipca_mensal_pct
ORDER BY mac.ano_mes ASC;
""".strip(),
    },
    {
        "nome": "D1B · Top 15 Ativos por Retorno Acumulado no Período (2016–2026)",
        "display": "table",
        "col": 0, "row": 7, "size_x": 24, "size_y": 8,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
WITH janela AS (
    SELECT
        ticker,
        nome_razao_social AS companhia,
        setor,
        FIRST_VALUE(preco_inicial) OVER (PARTITION BY ticker ORDER BY ano ASC)  AS px_ini,
        FIRST_VALUE(preco_final)   OVER (PARTITION BY ticker ORDER BY ano DESC) AS px_fim,
        ano,
        volume_financeiro_total,
        roe_pct,
        spread_roic_selic_pp
    FROM dw.vw_integrado_3_bases
    WHERE ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
      AND pregoes >= 15
)
SELECT
    ticker,
    MAX(companhia)                                                 AS companhia,
    MAX(setor)                                                     AS setor,
    COUNT(DISTINCT ano)                                            AS anos_listado,
    ROUND(MAX(px_ini), 2)                                          AS preco_inicial,
    ROUND(MAX(px_fim), 2)                                          AS preco_final,
    ROUND(((MAX(px_fim) / NULLIF(MAX(px_ini), 0)) - 1) * 100, 2)   AS retorno_periodo_pct,
    ROUND(SUM(volume_financeiro_total) / 1e9, 2)                   AS volume_total_bi_brl,
    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_medio_pct,
    ROUND(AVG(spread_roic_selic_pp) FILTER (
        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
    ), 2)                                                          AS spread_medio_pp
FROM janela
GROUP BY ticker
HAVING SUM(volume_financeiro_total) >= 500000000
   AND MAX(px_ini) > 0
ORDER BY retorno_periodo_pct DESC NULLS LAST
LIMIT 15;
""".strip(),
    },
    {
        "nome": "D3 · Comparativo Setorial Histórico (2016–2026): Volume, ROIC & Spread",
        "display": "bar",
        "col": 0, "row": 15, "size_x": 12, "size_y": 8,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
SELECT
    setor,
    ROUND(SUM(volume_financeiro_total) / 1e9, 2) AS volume_b3_bi,
    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_medio_pct,
    ROUND(AVG(spread_roic_selic_pp) FILTER (
        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
    ), 2) AS spread_roic_selic_pp
FROM dw.vw_integrado_3_bases
WHERE ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
GROUP BY setor
ORDER BY volume_b3_bi DESC NULLS LAST
LIMIT 10;
""".strip(),
    },
    {
        "nome": "D4A · Evolução Plurianual CVM: Receita, EBITDA e Lucro (2016–2025 · R$ bi)",
        "display": "line",
        "col": 12, "row": 15, "size_x": 12, "size_y": 8,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
SELECT
    ano::text AS ano_ref,
    ROUND(SUM(receita_liquida) / 1e9, 2) AS receita_bi_brl,
    ROUND(SUM(ebitda) / 1e9, 2)          AS ebitda_bi_brl,
    ROUND(SUM(lucro_liquido) / 1e9, 2)   AS lucro_bi_brl
FROM dw.vw_fundamentos_kpis
WHERE ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
GROUP BY ano
HAVING COUNT(DISTINCT empresa_id) >= 15
ORDER BY ano ASC;
""".strip(),
    },
    {
        "nome": "D4B · Ranking Plurianual: Lucratividade, Margens & Alavancagem (2016–2026)",
        "display": "table",
        "col": 0, "row": 23, "size_x": 24, "size_y": 8,
        "tags": {
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
WITH dedup_anual AS (
    SELECT DISTINCT ON (empresa_id, ano)
        empresa_id,
        ano,
        ticker,
        nome_razao_social AS companhia,
        setor,
        receita_liquida,
        ebitda,
        lucro_liquido,
        divida_liquida,
        divida_liq_ebitda,
        margem_ebit_pct,
        margem_liquida_pct,
        roe_pct
    FROM dw.vw_integrado_3_bases
    WHERE ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
      AND lucro_liquido IS NOT NULL
      AND receita_liquida > 0
    ORDER BY empresa_id, ano, volume_financeiro_total DESC NULLS LAST
)
SELECT
    MAX(ticker)                                                   AS ticker,
    MAX(companhia)                                                AS companhia,
    MAX(setor)                                                    AS setor,
    COUNT(DISTINCT ano)                                           AS anos_dfp,
    ROUND(SUM(receita_liquida) / 1e9, 2)                          AS receita_acum_bi,
    ROUND(SUM(ebitda) / 1e9, 2)                                   AS ebitda_acum_bi,
    ROUND(SUM(lucro_liquido) / 1e9, 2)                            AS lucro_acum_bi,
    ROUND(AVG(divida_liq_ebitda) FILTER (
        WHERE divida_liq_ebitda BETWEEN -5 AND 15
    ), 2)                                                         AS div_liq_ebitda_med,
    ROUND(AVG(margem_ebit_pct) FILTER (
        WHERE margem_ebit_pct BETWEEN -50 AND 100
    ), 2)                                                         AS margem_ebit_med_pct,
    ROUND(AVG(margem_liquida_pct) FILTER (
        WHERE margem_liquida_pct BETWEEN -50 AND 100
    ), 2)                                                         AS margem_liq_med_pct,
    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_med_pct
FROM dedup_anual
GROUP BY empresa_id
ORDER BY lucro_acum_bi DESC NULLS LAST
LIMIT 15;
""".strip(),
    },
    {
        "nome": "D5 · Raio-X Individual (2016–2026 · Preço Mensal vs. Selic)",
        "display": "line",
        "col": 0, "row": 31, "size_x": 12, "size_y": 8,
        "tags": {
            "ticker": _tag_text("ticker", "Ticker (ex.: WEGE3, PETR4)", "WEGE3"),
            "ano_inicio": _tag_num("ano_inicio", "Ano Início", 2016),
            "ano_fim": _tag_num("ano_fim", "Ano Fim", 2026),
        },
        "sql": """
SELECT
    m.ano_mes AS periodo,
    m.preco_final AS fechamento_brl,
    m.preco_medio_mes AS preco_medio_brl,
    mac.selic_media_pct AS selic_pct
FROM dw.vw_mercado_mensal m
LEFT JOIN dw.vw_macro_mensal mac
       ON mac.ano = m.ano AND mac.mes = m.mes
WHERE UPPER(m.ticker) = UPPER({{ticker}})
  AND m.ano BETWEEN {{ano_inicio}} AND {{ano_fim}}
ORDER BY m.ano_mes ASC;
""".strip(),
    },
    {
        "nome": "Simulador 10 Anos (2016→2026 · R$ 10 mil) · Lucro Líquido Real pós B3, IR & IPCA",
        "display": "table",
        "col": 12, "row": 31, "size_x": 12, "size_y": 8,
        "tags": {
            "data_inicio": _tag_date("data_inicio", "Data Compra", "2016-01-04"),
            "data_fim": _tag_date("data_fim", "Data Venda", "2026-09-30"),
        },
        "sql": """
WITH params AS (
    SELECT CAST({{data_inicio}} AS DATE) AS dt_ini,
           CAST({{data_fim}} AS DATE)    AS dt_fim,
           10000.00::numeric             AS aporte
),
ipca_f AS (
    SELECT COALESCE(EXP(SUM(LN(1 + COALESCE(ipca_mensal_pct, 0) / 100.0))), 1.0) AS fator_ipca
    FROM dw.vw_macro_mensal, params
    WHERE data_mes BETWEEN DATE_TRUNC('month', params.dt_ini) AND DATE_TRUNC('month', params.dt_fim)
),
base_ativos AS (
    SELECT
        da.ticker,
        de.nome_razao_social AS companhia,
        FIRST_VALUE(fm.preco_fechamento) OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa ASC)  AS px_ini,
        FIRST_VALUE(fm.preco_fechamento) OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa DESC) AS px_fim,
        ROW_NUMBER() OVER (PARTITION BY fm.ativo_id ORDER BY dd.data_completa DESC) AS rn
    FROM dw.fact_mercado fm
    JOIN dw.dim_data dd ON dd.data_id = fm.data_id
    JOIN dw.dim_ativo da ON da.ativo_id = fm.ativo_id
    JOIN dw.dim_empresa de ON de.empresa_id = fm.empresa_id
    CROSS JOIN params
    WHERE da.ticker IN ('WEGE3','PETR4','VALE3','ITUB4','BBAS3','PRIO3','SUZB3','ABEV3','RADL3','RENT3')
      AND dd.data_completa BETWEEN params.dt_ini AND params.dt_fim
      AND fm.preco_fechamento > 0
)
SELECT
    b.ticker,
    b.companhia,
    ROUND(b.px_ini, 2) AS preco_compra,
    ROUND(b.px_fim, 2) AS preco_venda,
    ROUND((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim, 2) AS bruto_final_brl,
    ROUND(
        ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003)
        - GREATEST(0, ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003) - p.aporte) * 0.15,
        2
    ) AS liquido_pos_b3_ir_brl,
    ROUND(p.aporte * i.fator_ipca, 2) AS capital_corrigido_ipca_brl,
    ROUND(
        (
            ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003)
            - GREATEST(0, ((p.aporte * (1 - 0.0003) / b.px_ini) * b.px_fim) * (1 - 0.0003) - p.aporte) * 0.15
        ) - (p.aporte * i.fator_ipca),
        2
    ) AS lucro_liquido_real_brl
FROM base_ativos b
CROSS JOIN params p
CROSS JOIN ipca_f i
WHERE b.rn = 1
ORDER BY lucro_liquido_real_brl DESC;
""".strip(),
    },
]

DASHBOARD_PARAMS = [
    {
        "id": "param-ano-inicio",
        "name": "Ano Início",
        "slug": "ano_inicio",
        "type": "number/=",
        "default": "2016",
    },
    {
        "id": "param-ano-fim",
        "name": "Ano Fim",
        "slug": "ano_fim",
        "type": "number/=",
        "default": "2026",
    },
    {
        "id": "param-ticker",
        "name": "Ticker (D5)",
        "slug": "ticker",
        "type": "string/=",
        "default": "WEGE3",
    },
]


class MetabaseClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None

    def _req(self, metodo: str, caminho: str, payload: dict | None = None):
        url = f"{self.base_url}{caminho}"
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["X-Metabase-Session"] = self.token
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Metabase HTTP {exc.code} em {metodo} {caminho}: {detalhe[:300]}") from exc

    def login(self, email: str, senha: str):
        res = self._req("POST", "/api/session", {"username": email, "password": senha})
        self.token = res.get("id")
        if not self.token:
            raise RuntimeError("Não foi possível obter sessão do Metabase. Verifique e-mail e senha.")

    def encontrar_banco_sharesiq(self) -> int:
        res = self._req("GET", "/api/database")
        bancos = res.get("data", res) if isinstance(res, dict) else res
        for b in bancos:
            nome = (b.get("name") or "").lower()
            det = b.get("details") or {}
            dbname = (det.get("dbname") or "").lower()
            if "sharesiq" in nome or dbname == "sharesiq":
                return int(b["id"])
        for b in bancos:
            if b.get("engine") == "postgres":
                return int(b["id"])
        raise RuntimeError("Nenhum banco PostgreSQL 'sharesiq' encontrado no Metabase.")

    def sincronizar_schema(self, db_id: int):
        try:
            self._req("POST", f"/api/database/{db_id}/sync_schema")
        except Exception:
            pass

    def obter_ou_criar_colecao(self, nome: str) -> int | None:
        try:
            colecoes = self._req("GET", "/api/collection")
            for c in colecoes:
                if (c.get("name") or "").strip().lower() == nome.strip().lower():
                    return int(c["id"])
        except Exception:
            return None
        try:
            criada = self._req("POST", "/api/collection", {
                "name": nome,
                "description": "Dashboards BI do SharesIQ (B3 x CVM x BCB · 2016–2026)",
            })
            return int(criada["id"])
        except Exception:
            # Fallback seguro: publica direto na coleção raiz ("Our analytics" / "Nossa análise")
            return None

    def criar_card_sql(
        self,
        db_id: int,
        col_id: int | None,
        nome: str,
        sql: str,
        display: str,
        tags: dict | None = None,
    ) -> int:
        native_block = {"query": sql}
        if tags:
            native_block["template-tags"] = tags
        payload = {
            "name": nome,
            "display": display,
            "visualization_settings": {},
            "dataset_query": {
                "type": "native",
                "database": db_id,
                "native": native_block,
            },
        }
        if col_id is not None:
            payload["collection_id"] = col_id
        criado = self._req("POST", "/api/card", payload)
        return int(criado["id"])

    def criar_dashboard(self, col_id: int | None, nome: str, cards_layout: list[dict]) -> int:
        corpo = {
            "name": nome,
            "description": "Central Histórica SharesIQ (2016–2026 · 5 Painéis Cruzados + Simulador B3 × CVM × BCB)",
            "parameters": DASHBOARD_PARAMS,
        }
        if col_id is not None:
            corpo["collection_id"] = col_id
        dash = self._req("POST", "/api/dashboard", corpo)
        dash_id = int(dash["id"])

        dashcards = []
        for idx, c in enumerate(cards_layout):
            tags = c.get("tags") or {}
            mappings = []
            if "ano_inicio" in tags:
                mappings.append({
                    "parameter_id": "param-ano-inicio",
                    "card_id": c["card_id"],
                    "target": ["variable", ["template-tag", "ano_inicio"]],
                })
            if "ano_fim" in tags:
                mappings.append({
                    "parameter_id": "param-ano-fim",
                    "card_id": c["card_id"],
                    "target": ["variable", ["template-tag", "ano_fim"]],
                })
            if "ticker" in tags:
                mappings.append({
                    "parameter_id": "param-ticker",
                    "card_id": c["card_id"],
                    "target": ["variable", ["template-tag", "ticker"]],
                })
            dashcards.append({
                "id": -(idx + 1),
                "card_id": c["card_id"],
                "row": c["row"],
                "col": c["col"],
                "size_x": c["size_x"],
                "size_y": c["size_y"],
                "parameter_mappings": mappings,
                "visualization_settings": {},
            })

        try:
            self._req("PUT", f"/api/dashboard/{dash_id}", {
                "parameters": DASHBOARD_PARAMS,
                "dashcards": dashcards,
            })
        except Exception:
            for c in cards_layout:
                self._req("POST", f"/api/dashboard/{dash_id}/cards", {
                    "cardId": c["card_id"],
                    "row": c["row"],
                    "col": c["col"],
                    "size_x": c["size_x"],
                    "size_y": c["size_y"],
                })
        return dash_id

    def tentar_link_publico(self, dash_id: int) -> str | None:
        try:
            self._req("PUT", "/api/setting/enable-public-sharing", {"value": True})
        except Exception:
            pass
        try:
            res = self._req("POST", f"/api/dashboard/{dash_id}/public_link")
            uuid = res.get("uuid")
            if uuid:
                return f"{self.base_url}/public/dashboard/{uuid}"
        except Exception:
            return None
        return None


def main():
    parser = argparse.ArgumentParser(description="Publica os dashboards históricos SharesIQ (2016–2026) no Metabase.")
    parser.add_argument("--url", default="http://localhost:3000", help="URL do Metabase (padrão: http://localhost:3000)")
    parser.add_argument("--email", help="E-mail de login do Metabase")
    parser.add_argument("--senha", help="Senha de login do Metabase")
    args = parser.parse_args()

    email = args.email or input("E-mail do Metabase: ").strip()
    senha = args.senha or getpass.getpass("Senha do Metabase: ")

    cli = MetabaseClient(args.url)
    print(f"[1/5] Conectando ao Metabase em {args.url}...")
    cli.login(email, senha)

    print("[2/5] Localizando banco PostgreSQL SharesIQ DW e sincronizando views...")
    db_id = cli.encontrar_banco_sharesiq()
    cli.sincronizar_schema(db_id)
    print(f"      Banco encontrado: database_id={db_id}")

    print("[3/5] Obtendo coleção destino...")
    col_id = cli.obter_ou_criar_colecao("SharesIQ · Central BI")

    print(f"[4/5] Publicando {len(CARDS_SHARESIQ)} cards históricos (2016–2026) com filtros interativos...")
    cards_layout = []
    for spec in CARDS_SHARESIQ:
        card_id = cli.criar_card_sql(
            db_id, col_id, spec["nome"], spec["sql"], spec["display"], spec.get("tags")
        )
        print(f"      + Card #{card_id}: {spec['nome']}")
        cards_layout.append({**spec, "card_id": card_id})

    print("[5/5] Montando Dashboard Histórico (2016–2026) com filtros no topo...")
    dash_id = cli.criar_dashboard(col_id, "SharesIQ · Central Histórica (2016–2026 · B3 × CVM × BCB)", cards_layout)
    public_url = cli.tentar_link_publico(dash_id)

    print("\n============================================================")
    print("DASHBOARD HISTÓRICO (2016–2026) PUBLICADO NO METABASE!")
    print(f"Abrir no Metabase: {args.url.rstrip('/')}/dashboard/{dash_id}")
    if public_url:
        print(f"Link Público (cole no site SharesIQ): {public_url}")
    else:
        print("Dica: no Metabase, clique no ícone de compartilhar para gerar o link público.")
    print("Filtros disponíveis no topo do Dashboard: Ano Início, Ano Fim e Ticker (D5).")
    print("============================================================")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n[ERRO] {exc}", file=sys.stderr)
        sys.exit(1)
