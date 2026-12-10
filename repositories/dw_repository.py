import calendar
from datetime import date
import math
from pathlib import Path

from database.conexao import conectar

_VIEWS_BI_VERIFICADAS = False

_NOMES_MES_CURTO = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
    7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
}


def schema_dw_existe():
    """Verifica se o schema dimensional dw e a tabela fact_mercado já foram criados."""
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = 'dw'
                      AND table_name = 'fact_mercado'
                )
            """)
            return cursor.fetchone()[0]
    finally:
        conexao.close()


def garantir_schema_dw():
    """Cria o schema dimensional dw (dimensões e tabelas fato) a partir de dw/schema_dw.sql
    caso ainda não exista no banco PostgreSQL."""
    if schema_dw_existe():
        return True

    caminho_sql = Path(__file__).resolve().parent.parent / "dw" / "schema_dw.sql"
    if not caminho_sql.exists():
        return False

    script_sql = caminho_sql.read_text(encoding="utf-8")
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute(script_sql)
        conexao.commit()
        return True
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def _tabela_dw_existe(cursor, nome_tabela):
    cursor.execute("""
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'dw'
              AND table_name = %s
        )
    """, (nome_tabela,))
    return cursor.fetchone()[0]


def _garantir_datas_em_dim_data(cursor, sql_select_datas, parametros=()):
    """Insere em dw.dim_data quaisquer datas retornadas pela subquery informada."""
    cursor.execute(f"""
        INSERT INTO dw.dim_data (
            data_id,
            data_completa,
            ano,
            trimestre,
            nome_trimestre,
            mes,
            nome_mes,
            ano_mes,
            dia,
            dia_semana,
            nome_dia_semana,
            eh_dia_util,
            eh_fim_semana
        )
        SELECT DISTINCT
            CAST(TO_CHAR(d.dt, 'YYYYMMDD') AS INTEGER) AS data_id,
            d.dt AS data_completa,
            EXTRACT(YEAR FROM d.dt)::SMALLINT AS ano,
            EXTRACT(QUARTER FROM d.dt)::SMALLINT AS trimestre,
            'T' || EXTRACT(QUARTER FROM d.dt)::TEXT AS nome_trimestre,
            EXTRACT(MONTH FROM d.dt)::SMALLINT AS mes,
            TO_CHAR(d.dt, 'TMMonth') AS nome_mes,
            TO_CHAR(d.dt, 'YYYY-MM') AS ano_mes,
            EXTRACT(DAY FROM d.dt)::SMALLINT AS dia,
            (EXTRACT(DOW FROM d.dt)::SMALLINT + 1) AS dia_semana,
            TO_CHAR(d.dt, 'TMDay') AS nome_dia_semana,
            CASE WHEN EXTRACT(DOW FROM d.dt) IN (0, 6) THEN FALSE ELSE TRUE END AS eh_dia_util,
            CASE WHEN EXTRACT(DOW FROM d.dt) IN (0, 6) THEN TRUE ELSE FALSE END AS eh_fim_semana
        FROM ({sql_select_datas}) d
        WHERE d.dt IS NOT NULL
        ON CONFLICT (data_id) DO NOTHING
    """, parametros)


def sincronizar_dw_incremental(data_minima=None):
    """Sincroniza de forma idempotente os dados operacionais do schema public
    para o modelo estrela no schema dw a partir de data_minima (se informada)."""
    if not schema_dw_existe():
        return 0

    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            # 1. Garante setor padrão na dim_setor
            cursor.execute("""
                INSERT INTO dw.dim_setor (setor, subsetor, segmento)
                SELECT
                    COALESCE(setor, 'Não Classificado'),
                    COALESCE(subsetor, 'Não Classificado'),
                    COALESCE(segmento, 'Não Classificado')
                FROM public.empresas
                ON CONFLICT (setor, subsetor, segmento) DO NOTHING
            """)

            # 2. Sincroniza dim_empresa
            cursor.execute("""
                INSERT INTO dw.dim_empresa (
                    empresa_id,
                    cnpj,
                    nome_razao_social,
                    nome_pregao,
                    setor_id
                )
                SELECT
                    e.id,
                    e.cnpj,
                    e.nome,
                    e.nome,
                    s.setor_id
                FROM public.empresas e
                LEFT JOIN dw.dim_setor s
                    ON s.setor = COALESCE(e.setor, 'Não Classificado')
                   AND s.subsetor = COALESCE(e.subsetor, 'Não Classificado')
                   AND s.segmento = COALESCE(e.segmento, 'Não Classificado')
                ON CONFLICT (empresa_id) DO UPDATE SET
                    nome_razao_social = EXCLUDED.nome_razao_social,
                    setor_id = EXCLUDED.setor_id
            """)

            # 3. Sincroniza dim_ativo
            cursor.execute("""
                INSERT INTO dw.dim_ativo (
                    ativo_id,
                    empresa_id,
                    ticker,
                    codigo_isin,
                    tipo_ativo,
                    mercado,
                    esta_ativo
                )
                SELECT
                    a.id,
                    a.empresa_id,
                    a.ticker,
                    a.isin,
                    a.tipo,
                    a.mercado,
                    a.ativo
                FROM public.ativos a
                ON CONFLICT (ativo_id) DO UPDATE SET
                    codigo_isin = COALESCE(EXCLUDED.codigo_isin, dw.dim_ativo.codigo_isin),
                    esta_ativo = EXCLUDED.esta_ativo
            """)

            # 4. Remove eventuais registros administrativos com fechamento zerado antes de sincronizar
            cursor.execute("DELETE FROM public.cotacoes WHERE fechamento IS NULL OR fechamento <= 0")
            cursor.execute("DELETE FROM dw.fact_mercado WHERE preco_fechamento IS NULL OR preco_fechamento <= 0")

            # 5. Sincroniza dim_data para todas as datas presentes nas cotações novas
            filtro_sql = "WHERE c.data >= %s" if data_minima else ""
            parametros = (data_minima,) if data_minima else ()

            _garantir_datas_em_dim_data(
                cursor,
                f"SELECT c.data AS dt FROM public.cotacoes c {filtro_sql}",
                parametros,
            )

            # 5. Sincroniza fact_mercado
            cursor.execute(f"""
                INSERT INTO dw.fact_mercado (
                    data_id,
                    ativo_id,
                    empresa_id,
                    setor_id,
                    preco_abertura,
                    preco_maximo,
                    preco_minimo,
                    preco_fechamento,
                    preco_medio,
                    volume_financeiro,
                    quantidade_negocios,
                    quantidade_titulos_negociados
                )
                SELECT
                    CAST(TO_CHAR(c.data, 'YYYYMMDD') AS INTEGER) AS data_id,
                    c.ativo_id,
                    a.empresa_id,
                    de.setor_id,
                    c.abertura,
                    c.maxima,
                    c.minima,
                    c.fechamento,
                    c.preco_medio,
                    c.volume,
                    c.quantidade_negocios,
                    c.quantidade_titulos_negociados
                FROM public.cotacoes c
                JOIN public.ativos a ON a.id = c.ativo_id
                JOIN dw.dim_empresa de ON de.empresa_id = a.empresa_id
                {filtro_sql}
                ON CONFLICT (ativo_id, data_id) DO UPDATE SET
                    preco_abertura = EXCLUDED.preco_abertura,
                    preco_maximo = EXCLUDED.preco_maximo,
                    preco_minimo = EXCLUDED.preco_minimo,
                    preco_fechamento = EXCLUDED.preco_fechamento,
                    preco_medio = EXCLUDED.preco_medio,
                    volume_financeiro = EXCLUDED.volume_financeiro,
                    quantidade_negocios = EXCLUDED.quantidade_negocios,
                    quantidade_titulos_negociados = EXCLUDED.quantidade_titulos_negociados
            """, parametros)

            linhas_afetadas = cursor.rowcount

            # 6. Sincroniza fact_fundamentos (se a tabela existir no DW)
            if _tabela_dw_existe(cursor, "fact_fundamentos"):
                _garantir_datas_em_dim_data(
                    cursor,
                    "SELECT f.data_referencia AS dt FROM public.fundamentos f",
                )
                cursor.execute("""
                    INSERT INTO dw.fact_fundamentos (
                        data_id,
                        empresa_id,
                        setor_id,
                        receita_liquida,
                        lucro_liquido,
                        ebit,
                        ebitda,
                        ativo_total,
                        passivo_total,
                        patrimonio_liquido,
                        divida_bruta,
                        caixa_equivalentes
                    )
                    SELECT
                        CAST(TO_CHAR(f.data_referencia, 'YYYYMMDD') AS INTEGER) AS data_id,
                        f.empresa_id,
                        de.setor_id,
                        f.receita,
                        f.lucro_liquido,
                        f.ebit,
                        f.ebitda,
                        f.ativo_total,
                        f.passivo_total,
                        f.patrimonio_liquido,
                        f.divida_bruta,
                        f.caixa
                    FROM public.fundamentos f
                    JOIN dw.dim_empresa de ON de.empresa_id = f.empresa_id
                    ON CONFLICT (empresa_id, data_id) DO UPDATE SET
                        receita_liquida = EXCLUDED.receita_liquida,
                        lucro_liquido = EXCLUDED.lucro_liquido,
                        ebit = EXCLUDED.ebit,
                        ebitda = EXCLUDED.ebitda,
                        ativo_total = EXCLUDED.ativo_total,
                        passivo_total = EXCLUDED.passivo_total,
                        patrimonio_liquido = EXCLUDED.patrimonio_liquido,
                        divida_bruta = EXCLUDED.divida_bruta,
                        caixa_equivalentes = EXCLUDED.caixa_equivalentes
                """)

            # 7. Sincroniza fact_macro (se a tabela existir no DW)
            if _tabela_dw_existe(cursor, "fact_macro"):
                _garantir_datas_em_dim_data(
                    cursor,
                    "SELECT m.data AS dt FROM public.indicadores_macro m",
                )
                cursor.execute("""
                    INSERT INTO dw.fact_macro (
                        data_id,
                        selic_meta,
                        ipca_mensal,
                        taxa_cambio_dolar,
                        indice_ibc_br,
                        saldo_credito_total,
                        taxa_inadimplencia
                    )
                    SELECT
                        CAST(TO_CHAR(m.data, 'YYYYMMDD') AS INTEGER) AS data_id,
                        m.selic,
                        m.ipca,
                        m.dolar,
                        m.ibc_br,
                        m.credito_total,
                        m.inadimplencia
                    FROM public.indicadores_macro m
                    ON CONFLICT (data_id) DO UPDATE SET
                        selic_meta = COALESCE(EXCLUDED.selic_meta, dw.fact_macro.selic_meta),
                        ipca_mensal = COALESCE(EXCLUDED.ipca_mensal, dw.fact_macro.ipca_mensal),
                        taxa_cambio_dolar = COALESCE(EXCLUDED.taxa_cambio_dolar, dw.fact_macro.taxa_cambio_dolar),
                        indice_ibc_br = COALESCE(EXCLUDED.indice_ibc_br, dw.fact_macro.indice_ibc_br),
                        saldo_credito_total = COALESCE(EXCLUDED.saldo_credito_total, dw.fact_macro.saldo_credito_total),
                        taxa_inadimplencia = COALESCE(EXCLUDED.taxa_inadimplencia, dw.fact_macro.taxa_inadimplencia)
                """)

            # 8. Sincroniza fact_dividendos (se a tabela existir no DW)
            if _tabela_dw_existe(cursor, "fact_dividendos"):
                _garantir_datas_em_dim_data(
                    cursor,
                    """
                    SELECT d.data_com AS dt FROM public.dividendos d WHERE d.data_com IS NOT NULL
                    UNION
                    SELECT d.data_pagamento AS dt FROM public.dividendos d WHERE d.data_pagamento IS NOT NULL
                    """,
                )
                cursor.execute("""
                    INSERT INTO dw.fact_dividendos (
                        data_com_id,
                        data_pagamento_id,
                        ativo_id,
                        empresa_id,
                        tipo_provento,
                        valor_por_acao
                    )
                    SELECT
                        CASE WHEN d.data_com IS NOT NULL THEN CAST(TO_CHAR(d.data_com, 'YYYYMMDD') AS INTEGER) ELSE NULL END,
                        CASE WHEN d.data_pagamento IS NOT NULL THEN CAST(TO_CHAR(d.data_pagamento, 'YYYYMMDD') AS INTEGER) ELSE NULL END,
                        d.ativo_id,
                        a.empresa_id,
                        d.tipo,
                        d.valor_por_acao
                    FROM public.dividendos d
                    JOIN public.ativos a ON a.id = d.ativo_id
                    WHERE NOT EXISTS (
                        SELECT 1 FROM dw.fact_dividendos fd
                        WHERE fd.ativo_id = d.ativo_id
                          AND fd.tipo_provento = d.tipo
                          AND fd.valor_por_acao = d.valor_por_acao
                          AND COALESCE(fd.data_com_id, -1) = COALESCE(CAST(TO_CHAR(d.data_com, 'YYYYMMDD') AS INTEGER), -1)
                          AND COALESCE(fd.data_pagamento_id, -1) = COALESCE(CAST(TO_CHAR(d.data_pagamento, 'YYYYMMDD') AS INTEGER), -1)
                    )
                """)

            # 9. Atualiza Materialized Views de BI (se existirem)
            cursor.execute("""
                SELECT matviewname
                FROM pg_matviews
                WHERE schemaname = 'dw'
                  AND matviewname IN ('mv_mercado_anual', 'mv_mercado_mensal')
            """)
            for (mv_nome,) in cursor.fetchall():
                cursor.execute(f"REFRESH MATERIALIZED VIEW dw.{mv_nome}")

        conexao.commit()
        return linhas_afetadas

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def obter_resumo_dw():
    """Retorna contagens e métricas gerais da camada dimensional (schema dw)."""
    if not schema_dw_existe():
        return {
            "dw_disponivel": False,
            "total_empresas": 0,
            "total_ativos": 0,
            "total_setores": 0,
            "total_datas": 0,
            "total_fatos_mercado": 0,
            "total_fatos_fundamentos": 0,
            "total_fatos_dividendos": 0,
            "total_fatos_macro": 0,
            "ultima_data_mercado": None,
        }

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    (SELECT COUNT(*) FROM dw.dim_empresa),
                    (SELECT COUNT(*) FROM dw.dim_ativo),
                    (SELECT COUNT(*) FROM dw.dim_setor),
                    (SELECT COUNT(*) FROM dw.dim_data),
                    (SELECT COUNT(*) FROM dw.fact_mercado),
                    (SELECT MAX(d.data_completa)
                     FROM dw.fact_mercado fm
                     JOIN dw.dim_data d ON d.data_id = fm.data_id)
            """)
            emp, atv, st, dt, fm, ult_data = cursor.fetchone()

            ff = 0
            if _tabela_dw_existe(cursor, "fact_fundamentos"):
                cursor.execute("SELECT COUNT(*) FROM dw.fact_fundamentos")
                ff = cursor.fetchone()[0]

            fdiv = 0
            if _tabela_dw_existe(cursor, "fact_dividendos"):
                cursor.execute("SELECT COUNT(*) FROM dw.fact_dividendos")
                fdiv = cursor.fetchone()[0]

            fmac = 0
            if _tabela_dw_existe(cursor, "fact_macro"):
                cursor.execute("SELECT COUNT(*) FROM dw.fact_macro")
                fmac = cursor.fetchone()[0]

            return {
                "dw_disponivel": True,
                "total_empresas": emp,
                "total_ativos": atv,
                "total_setores": st,
                "total_datas": dt,
                "total_fatos_mercado": fm,
                "total_fatos_fundamentos": ff,
                "total_fatos_dividendos": fdiv,
                "total_fatos_macro": fmac,
                "ultima_data_mercado": ult_data,
            }
    finally:
        conexao.close()


def consultar_fact_mercado(
    ticker=None,
    setor=None,
    ano=None,
    trimestre=None,
    data_inicio=None,
    data_fim=None,
    limite=252
):
    """Consulta analítica no modelo estrela (dw.fact_mercado + dimensões)."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        condicoes = []
        parametros = []

        if ticker:
            condicoes.append("UPPER(da.ticker) = UPPER(%s)")
            parametros.append(ticker.strip())

        if setor:
            condicoes.append("UPPER(ds.setor) LIKE UPPER(%s)")
            parametros.append(f"%{setor.strip()}%")

        if ano is not None:
            condicoes.append("dd.ano = %s")
            parametros.append(int(ano))

        if trimestre is not None:
            condicoes.append("dd.trimestre = %s")
            parametros.append(int(trimestre))

        if data_inicio:
            condicoes.append("dd.data_completa >= %s")
            parametros.append(data_inicio)

        if data_fim:
            condicoes.append("dd.data_completa <= %s")
            parametros.append(data_fim)

        where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
        limite_int = max(1, min(int(limite or 252), 5000))
        parametros.append(limite_int)

        with conexao.cursor() as cursor:
            cursor.execute(f"""
                SELECT
                    fm.id,
                    dd.data_id,
                    dd.data_completa,
                    dd.ano,
                    dd.trimestre,
                    dd.nome_trimestre,
                    da.ativo_id,
                    da.ticker,
                    da.tipo_ativo,
                    de.empresa_id,
                    de.nome_razao_social,
                    ds.setor,
                    ds.subsetor,
                    ds.segmento,
                    fm.preco_abertura,
                    fm.preco_maximo,
                    fm.preco_minimo,
                    fm.preco_fechamento,
                    fm.volume_financeiro,
                    fm.quantidade_negocios,
                    fm.preco_medio,
                    fm.quantidade_titulos_negociados
                FROM dw.fact_mercado fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                JOIN dw.dim_ativo da ON da.ativo_id = fm.ativo_id
                JOIN dw.dim_empresa de ON de.empresa_id = fm.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = fm.setor_id
                {where_sql}
                ORDER BY dd.data_completa DESC, da.ticker ASC
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()
    finally:
        conexao.close()


def consultar_fact_fundamentos(ticker=None, empresa_id=None, ano=None, limite=100):
    """Consulta analítica em dw.fact_fundamentos enriquecida com dim_empresa, dim_setor e dim_data."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            if not _tabela_dw_existe(cursor, "fact_fundamentos"):
                return []

            condicoes = []
            parametros = []

            if empresa_id is not None:
                condicoes.append("ff.empresa_id = %s")
                parametros.append(int(empresa_id))

            if ticker:
                condicoes.append("""
                    EXISTS (
                        SELECT 1 FROM dw.dim_ativo da
                        WHERE da.empresa_id = ff.empresa_id
                          AND UPPER(da.ticker) = UPPER(%s)
                    )
                """)
                parametros.append(ticker.strip())

            if ano is not None:
                condicoes.append("dd.ano = %s")
                parametros.append(int(ano))

            where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
            limite_int = max(1, min(int(limite or 100), 2000))
            parametros.append(limite_int)

            cursor.execute(f"""
                SELECT
                    ff.id,
                    dd.data_id,
                    dd.data_completa,
                    dd.ano,
                    dd.trimestre,
                    de.empresa_id,
                    de.nome_razao_social,
                    de.cnpj,
                    ds.setor,
                    ff.receita_liquida,
                    ff.lucro_liquido,
                    ff.ebit,
                    ff.ebitda,
                    ff.ativo_total,
                    ff.passivo_total,
                    ff.patrimonio_liquido,
                    ff.divida_bruta,
                    ff.caixa_equivalentes
                FROM dw.fact_fundamentos ff
                JOIN dw.dim_data dd ON dd.data_id = ff.data_id
                JOIN dw.dim_empresa de ON de.empresa_id = ff.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = ff.setor_id
                {where_sql}
                ORDER BY dd.data_completa DESC, de.nome_razao_social ASC
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()
    finally:
        conexao.close()


def consultar_fact_macro(ano=None, data_inicio=None, data_fim=None, limite=252):
    """Consulta analítica em dw.fact_macro enriquecida com dim_data."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            if not _tabela_dw_existe(cursor, "fact_macro"):
                return []

            condicoes = []
            parametros = []

            if ano is not None:
                condicoes.append("dd.ano = %s")
                parametros.append(int(ano))

            if data_inicio:
                condicoes.append("dd.data_completa >= %s")
                parametros.append(data_inicio)

            if data_fim:
                condicoes.append("dd.data_completa <= %s")
                parametros.append(data_fim)

            where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
            limite_int = max(1, min(int(limite or 252), 5000))
            parametros.append(limite_int)

            cursor.execute(f"""
                SELECT
                    fm.id,
                    dd.data_id,
                    dd.data_completa,
                    dd.ano,
                    dd.trimestre,
                    dd.ano_mes,
                    fm.selic_meta,
                    fm.ipca_mensal,
                    fm.taxa_cambio_dolar,
                    fm.indice_ibc_br,
                    fm.saldo_credito_total,
                    fm.taxa_inadimplencia
                FROM dw.fact_macro fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                {where_sql}
                ORDER BY dd.data_completa DESC
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()
    finally:
        conexao.close()


def consultar_agregado_setorial_dw(ano=None):
    """Agregação OLAP por setor econômico (dw.dim_setor) combinando
    volume negociado, quantidade de ativos e indicadores fundamentalistas."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            filtro_ano = "WHERE dd.ano = %s" if ano is not None else ""
            params = (int(ano),) if ano is not None else ()

            cursor.execute(f"""
                SELECT
                    COALESCE(ds.setor, 'Não Classificado') AS setor,
                    COUNT(DISTINCT fm.ativo_id) AS qtd_ativos,
                    COUNT(DISTINCT fm.empresa_id) AS qtd_empresas,
                    COALESCE(SUM(fm.volume_financeiro), 0) AS volume_total,
                    COALESCE(SUM(fm.quantidade_negocios), 0) AS negocios_total,
                    AVG(fm.preco_fechamento) AS preco_medio_fechamento,
                    MIN(dd.data_completa) AS data_inicial,
                    MAX(dd.data_completa) AS data_final
                FROM dw.fact_mercado fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = fm.setor_id
                {filtro_ano}
                GROUP BY COALESCE(ds.setor, 'Não Classificado')
                ORDER BY volume_total DESC
            """, params)

            return cursor.fetchall()
    finally:
        conexao.close()


def consultar_fact_dividendos(ticker=None, ativo_id=None, ano=None, limite=100):
    """Consulta analítica em dw.fact_dividendos enriquecida com dim_ativo, dim_empresa e dim_data."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            if not _tabela_dw_existe(cursor, "fact_dividendos"):
                return []

            condicoes = []
            parametros = []

            if ativo_id is not None:
                condicoes.append("fd.ativo_id = %s")
                parametros.append(int(ativo_id))

            if ticker:
                condicoes.append("UPPER(da.ticker) = UPPER(%s)")
                parametros.append(ticker.strip())

            if ano is not None:
                condicoes.append("COALESCE(dd_pag.ano, dd_com.ano) = %s")
                parametros.append(int(ano))

            where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
            limite_int = max(1, min(int(limite or 100), 2000))
            parametros.append(limite_int)

            cursor.execute(f"""
                SELECT
                    fd.id,
                    fd.ativo_id,
                    da.ticker,
                    fd.empresa_id,
                    de.nome_razao_social,
                    fd.data_com_id,
                    dd_com.data_completa AS data_com,
                    fd.data_pagamento_id,
                    dd_pag.data_completa AS data_pagamento,
                    fd.tipo_provento,
                    fd.valor_por_acao
                FROM dw.fact_dividendos fd
                JOIN dw.dim_ativo da ON da.ativo_id = fd.ativo_id
                JOIN dw.dim_empresa de ON de.empresa_id = fd.empresa_id
                LEFT JOIN dw.dim_data dd_com ON dd_com.data_id = fd.data_com_id
                LEFT JOIN dw.dim_data dd_pag ON dd_pag.data_id = fd.data_pagamento_id
                {where_sql}
                ORDER BY COALESCE(dd_pag.data_completa, dd_com.data_completa) DESC NULLS LAST
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()
    finally:
        conexao.close()


def listar_dim_setores():
    """Lista todas as linhas da dimensão dw.dim_setor."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    setor_id,
                    setor,
                    subsetor,
                    segmento
                FROM dw.dim_setor
                ORDER BY setor, subsetor, segmento
            """)
            return cursor.fetchall()
    finally:
        conexao.close()


def listar_dim_empresas():
    """Lista todas as linhas da dimensão dw.dim_empresa enriquecidas com dw.dim_setor."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    de.empresa_id,
                    de.cnpj,
                    de.nome_razao_social,
                    de.nome_pregao,
                    de.setor_id,
                    ds.setor,
                    ds.subsetor,
                    ds.segmento,
                    de.data_criacao
                FROM dw.dim_empresa de
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                ORDER BY de.nome_razao_social ASC
            """)
            return cursor.fetchall()
    finally:
        conexao.close()


def listar_dim_ativos():
    """Lista todas as linhas da dimensão dw.dim_ativo enriquecidas com dw.dim_empresa."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    da.ativo_id,
                    da.empresa_id,
                    de.nome_razao_social,
                    da.ticker,
                    da.codigo_isin,
                    da.tipo_ativo,
                    da.mercado,
                    da.esta_ativo
                FROM dw.dim_ativo da
                JOIN dw.dim_empresa de ON de.empresa_id = da.empresa_id
                ORDER BY da.ticker ASC
            """)
            return cursor.fetchall()
    finally:
        conexao.close()


def listar_dim_datas(ano=None, limite=252):
    """Lista as datas do calendário dimensional dw.dim_data."""
    if not schema_dw_existe():
        return []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            where_sql = "WHERE ano = %s" if ano is not None else ""
            limite_int = max(1, min(int(limite or 252), 5000))
            params = (int(ano), limite_int) if ano is not None else (limite_int,)

            cursor.execute(f"""
                SELECT
                    data_id,
                    data_completa,
                    ano,
                    trimestre,
                    nome_trimestre,
                    mes,
                    nome_mes,
                    ano_mes,
                    dia,
                    dia_semana,
                    nome_dia_semana,
                    eh_dia_util,
                    eh_fim_semana
                FROM dw.dim_data
                {where_sql}
                ORDER BY data_completa DESC
                LIMIT %s
            """, params)
            return cursor.fetchall()
    finally:
        conexao.close()


def garantir_views_bi(forcar=False):
    """Aplica dw/views_bi.sql no schema dw (5 views analíticas + 2 materialized views)."""
    global _VIEWS_BI_VERIFICADAS
    if _VIEWS_BI_VERIFICADAS and not forcar:
        return True
    if not schema_dw_existe():
        return False

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            if not forcar:
                cursor.execute("""
                    SELECT COUNT(*)
                    FROM information_schema.views
                    WHERE table_schema = 'dw'
                      AND table_name IN (
                          'vw_mercado_anual', 'vw_mercado_mensal',
                          'vw_fundamentos_kpis', 'vw_macro_mensal',
                          'vw_integrado_3_bases'
                      )
                """)
                views_ok = cursor.fetchone()[0] == 5
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'dw'
                          AND table_name = 'vw_integrado_3_bases'
                          AND column_name = 'divida_liq_ebitda'
                    )
                """)
                col_ok = cursor.fetchone()[0]
                cursor.execute("""
                    SELECT COUNT(*)
                    FROM pg_matviews
                    WHERE schemaname = 'dw'
                      AND matviewname IN ('mv_mercado_anual', 'mv_mercado_mensal')
                """)
                mvs_ok = cursor.fetchone()[0] == 2
                if views_ok and col_ok and mvs_ok:
                    _VIEWS_BI_VERIFICADAS = True
                    return True

            caminho_sql = Path(__file__).resolve().parent.parent / "dw" / "views_bi.sql"
            if not caminho_sql.exists():
                return False

            script_sql = caminho_sql.read_text(encoding="utf-8")
            cursor.execute(script_sql)
        conexao.commit()
        _VIEWS_BI_VERIFICADAS = True
        return True
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def obter_bi_mercado(ano=2025, setor=None):
    """Retorna KPIs e séries agregadas do Dashboard de Mercado & Liquidez (B3)."""
    garantir_views_bi()
    ano_int = int(ano or 2025)
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            filtro_setor = "AND UPPER(setor) LIKE UPPER(%s)" if setor else ""
            params_ano = (ano_int, f"%{setor.strip()}%") if setor else (ano_int,)

            cursor.execute(f"""
                SELECT
                    COUNT(DISTINCT ticker),
                    COALESCE(SUM(volume_financeiro_total), 0),
                    COALESCE(SUM(quantidade_negocios_total), 0),
                    COALESCE(SUM(titulos_negociados_total), 0),
                    ROUND(AVG(retorno_acumulado_pct) FILTER (
                        WHERE pregoes >= 100 AND retorno_acumulado_pct BETWEEN -90 AND 400
                    ), 2)
                FROM dw.vw_mercado_anual
                WHERE ano = %s {filtro_setor}
            """, params_ano)
            tot_atv, vol_tot, neg_tot, tit_tot, ret_med = cursor.fetchone()

            cursor.execute(f"""
                SELECT
                    ticker,
                    nome_razao_social,
                    setor,
                    preco_inicial,
                    preco_final,
                    preco_medio_ano,
                    retorno_acumulado_pct,
                    volume_financeiro_total,
                    quantidade_negocios_total,
                    titulos_negociados_total
                FROM dw.vw_mercado_anual
                WHERE ano = %s
                  AND pregoes >= 100
                  AND volume_financeiro_total >= 200000000
                  {filtro_setor}
                ORDER BY retorno_acumulado_pct DESC NULLS LAST
                LIMIT 15
            """, params_ano)
            top_retorno = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "preco_inicial": r[3],
                    "preco_final": r[4],
                    "preco_medio": r[5],
                    "retorno_pct": r[6],
                    "volume": r[7],
                    "negocios": r[8],
                    "titulos": r[9],
                }
                for r in cursor.fetchall()
            ]

            cursor.execute("""
                SELECT
                    setor,
                    COUNT(DISTINCT ticker) AS qtd_ativos,
                    ROUND(SUM(volume_financeiro_total) / 1e9, 2) AS vol_bi,
                    SUM(quantidade_negocios_total) AS negocios,
                    ROUND(AVG(retorno_acumulado_pct) FILTER (
                        WHERE pregoes >= 100 AND retorno_acumulado_pct BETWEEN -90 AND 400
                    ), 2) AS ret_med
                FROM dw.vw_mercado_anual
                WHERE ano = %s
                GROUP BY setor
                ORDER BY vol_bi DESC NULLS LAST
                LIMIT 10
            """, (ano_int,))
            por_setor = [
                {
                    "setor": r[0],
                    "qtd_ativos": r[1],
                    "volume_bi": r[2],
                    "negocios": r[3],
                    "retorno_medio_pct": r[4],
                }
                for r in cursor.fetchall()
            ]

            cursor.execute("""
                SELECT
                    ano,
                    ROUND(SUM(volume_financeiro_total) / 1e12, 3) AS vol_tri,
                    SUM(quantidade_negocios_total) AS negocios,
                    COUNT(DISTINCT ticker) AS ativos
                FROM dw.vw_mercado_anual
                GROUP BY ano
                ORDER BY ano ASC
            """)
            evolucao_anual = [
                {
                    "ano": r[0],
                    "volume_tri": r[1],
                    "negocios": r[2],
                    "ativos": r[3],
                }
                for r in cursor.fetchall()
            ]

            return {
                "ano": ano_int,
                "kpis": {
                    "ativos_negociados": tot_atv or 0,
                    "volume_financeiro_total": vol_tot,
                    "quantidade_negocios_total": neg_tot or 0,
                    "titulos_negociados_total": tit_tot or 0,
                    "retorno_medio_pct": ret_med,
                },
                "top_retorno": top_retorno,
                "por_setor": por_setor,
                "evolucao_anual": evolucao_anual,
            }
    finally:
        conexao.close()


def obter_bi_fundamentos(ano=2024, setor=None):
    """Retorna KPIs e rankings do Dashboard de Fundamentos Contábeis (CVM)."""
    garantir_views_bi()
    ano_int = int(ano or 2024)
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            filtro_setor = "AND UPPER(setor) LIKE UPPER(%s)" if setor else ""
            params_ano = (ano_int, f"%{setor.strip()}%") if setor else (ano_int,)

            cursor.execute(f"""
                SELECT
                    COUNT(DISTINCT empresa_id),
                    COALESCE(SUM(receita_liquida), 0),
                    COALESCE(SUM(ebitda), 0),
                    COALESCE(SUM(lucro_liquido), 0),
                    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2),
                    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2),
                    ROUND(AVG(margem_liquida_pct) FILTER (WHERE margem_liquida_pct BETWEEN -50 AND 100), 2)
                FROM dw.vw_fundamentos_kpis
                WHERE ano = %s {filtro_setor}
            """, params_ano)
            qtd_emp, rec_tot, ebitda_tot, luc_tot, roe_med, roic_med, mg_med = cursor.fetchone()

            cursor.execute(f"""
                SELECT
                    nome_razao_social,
                    cnpj,
                    setor,
                    receita_liquida,
                    ebit,
                    ebitda,
                    lucro_liquido,
                    divida_liquida,
                    roe_pct,
                    roic_pct,
                    margem_ebit_pct,
                    margem_liquida_pct
                FROM dw.vw_fundamentos_kpis
                WHERE ano = %s
                  AND patrimonio_liquido > 0
                  {filtro_setor}
                ORDER BY lucro_liquido DESC NULLS LAST
                LIMIT 20
            """, params_ano)
            top_empresas = [
                {
                    "empresa": r[0],
                    "cnpj": r[1],
                    "setor": r[2],
                    "receita_liquida": r[3],
                    "ebit": r[4],
                    "ebitda": r[5],
                    "lucro_liquido": r[6],
                    "divida_liquida": r[7],
                    "roe_pct": r[8],
                    "roic_pct": r[9],
                    "margem_ebit_pct": r[10],
                    "margem_liquida_pct": r[11],
                }
                for r in cursor.fetchall()
            ]

            cursor.execute("""
                SELECT
                    setor,
                    COUNT(DISTINCT empresa_id) AS qtd,
                    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_med,
                    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_med,
                    ROUND(AVG(margem_liquida_pct) FILTER (WHERE margem_liquida_pct BETWEEN -50 AND 100), 2) AS mg_med
                FROM dw.vw_fundamentos_kpis
                WHERE ano = %s
                GROUP BY setor
                HAVING COUNT(DISTINCT empresa_id) >= 3
                ORDER BY roe_med DESC NULLS LAST
                LIMIT 10
            """, (ano_int,))
            por_setor = [
                {
                    "setor": r[0],
                    "qtd_empresas": r[1],
                    "roe_medio_pct": r[2],
                    "roic_medio_pct": r[3],
                    "margem_liquida_media_pct": r[4],
                }
                for r in cursor.fetchall()
            ]

            return {
                "ano": ano_int,
                "kpis": {
                    "empresas_analisadas": qtd_emp or 0,
                    "receita_agregada": rec_tot,
                    "ebitda_agregado": ebitda_tot,
                    "lucro_agregado": luc_tot,
                    "roe_medio_pct": roe_med,
                    "roic_medio_pct": roic_med,
                    "margem_liquida_media_pct": mg_med,
                },
                "top_empresas": top_empresas,
                "por_setor": por_setor,
            }
    finally:
        conexao.close()


def obter_bi_macro(ano_inicio=2016):
    """Retorna KPIs atuais e séries mensais consolidadas do Dashboard Macroeconômico (BCB)."""
    garantir_views_bi()
    ano_ini = int(ano_inicio or 2016)
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    ano,
                    mes,
                    ano_mes,
                    selic_media_pct,
                    ipca_mensal_pct,
                    dolar_ptax_medio,
                    ibc_br,
                    saldo_credito_mi,
                    inadimplencia_pct
                FROM dw.vw_macro_mensal
                WHERE ano >= %s
                ORDER BY ano ASC, mes ASC
            """, (ano_ini,))
            serie = [
                {
                    "ano": r[0],
                    "mes": r[1],
                    "ano_mes": r[2],
                    "selic": r[3],
                    "ipca": r[4],
                    "dolar": r[5],
                    "ibc_br": r[6],
                    "saldo_credito_mi": r[7],
                    "inadimplencia": r[8],
                }
                for r in cursor.fetchall()
            ]

            def ultimo_val(campo):
                for item in reversed(serie):
                    if item[campo] is not None:
                        return item[campo]
                return None

            return {
                "ano_inicio": ano_ini,
                "kpis_atuais": {
                    "selic_meta": ultimo_val("selic"),
                    "ipca_mensal": ultimo_val("ipca"),
                    "dolar_ptax": ultimo_val("dolar"),
                    "ibc_br": ultimo_val("ibc_br"),
                    "saldo_credito_mi": ultimo_val("saldo_credito_mi"),
                    "inadimplencia": ultimo_val("inadimplencia"),
                },
                "serie_mensal": serie,
            }
    finally:
        conexao.close()


def obter_bi_integrado(ano=2024, setor=None):
    """Retorna cruzamento completo B3 x CVM x BCB (ciclos macro vs. bolsa e destaques 3 bases)."""
    garantir_views_bi()
    ano_int = int(ano or 2024)
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    ano,
                    ROUND(AVG(retorno_acumulado_pct) FILTER (
                        WHERE volume_financeiro_total >= 200000000
                          AND retorno_acumulado_pct BETWEEN -90 AND 300
                    ), 2) AS retorno_medio_bolsa,
                    MAX(selic_media_ano_pct) AS selic_media,
                    MAX(ipca_acumulado_ano_pct) AS ipca_acum,
                    MAX(dolar_medio_ano) AS dolar_medio
                FROM dw.vw_integrado_3_bases
                GROUP BY ano
                ORDER BY ano ASC
            """)
            ciclos = [
                {
                    "ano": r[0],
                    "retorno_medio_bolsa_pct": r[1],
                    "selic_media_pct": r[2],
                    "ipca_acumulado_pct": r[3],
                    "dolar_medio": r[4],
                }
                for r in cursor.fetchall()
            ]

            filtro_setor = "AND UPPER(setor) LIKE UPPER(%s)" if setor else ""
            params = (ano_int, f"%{setor.strip()}%") if setor else (ano_int,)
            cursor.execute(f"""
                SELECT
                    ticker,
                    nome_razao_social,
                    setor,
                    preco_final,
                    retorno_acumulado_pct,
                    lucro_liquido,
                    roe_pct,
                    roic_pct,
                    margem_liquida_pct,
                    selic_media_ano_pct,
                    spread_roic_selic_pp
                FROM dw.vw_integrado_3_bases
                WHERE ano = %s
                  AND lucro_liquido IS NOT NULL
                  AND roe_pct IS NOT NULL
                  AND volume_financeiro_total >= 200000000
                  {filtro_setor}
                ORDER BY spread_roic_selic_pp DESC NULLS LAST
                LIMIT 20
            """, params)
            destaques = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "preco_final": r[3],
                    "retorno_pct": r[4],
                    "lucro_liquido": r[5],
                    "roe_pct": r[6],
                    "roic_pct": r[7],
                    "margem_liquida_pct": r[8],
                    "selic_media_pct": r[9],
                    "spread_roic_selic_pp": r[10],
                }
                for r in cursor.fetchall()
            ]

            return {
                "ano": ano_int,
                "ciclos_anuais": ciclos,
                "destaques_3_bases": destaques,
            }
    finally:
        conexao.close()


def obter_bi_central(
    granularidade="mensal",
    ano=2025,
    setor=None,
    ticker="WEGE3",
):
    """Retorna em uma única chamada o payload completo da Central de Dashboards (5 painéis cruzados)
    com suporte a granularidade Anual (2016-2026) e Mensal (Jan-Dez do ano selecionado),
    filtros globais (ano, setor, ticker), fundamentos/alavancagem e raio-x de companhia."""
    garantir_views_bi()

    gran = "anual" if str(granularidade or "").strip().lower() == "anual" else "mensal"
    ano_int = int(ano or 2025)
    setor_limpo = setor.strip() if setor and setor.strip() else None
    ticker_limpo = ticker.strip().upper() if ticker and ticker.strip() else "WEGE3"

    def _conds_filtros(alias="", incluir_setor=True):
        pref = f"{alias}." if alias else ""
        if incluir_setor and setor_limpo:
            return f" AND UPPER({pref}setor) = UPPER(%s)", [setor_limpo]
        return "", []

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            # --------------------------------------------------------
            # 0. METADADOS E FILTROS DISPONÍVEIS
            # --------------------------------------------------------
            cursor.execute("""
                SELECT DISTINCT dd.ano
                FROM dw.fact_mercado fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                ORDER BY dd.ano DESC
            """)
            anos_disp = [r[0] for r in cursor.fetchall()]

            cursor.execute("""
                SELECT DISTINCT COALESCE(ds.setor, 'Não Classificado') AS setor
                FROM dw.dim_empresa de
                JOIN dw.dim_ativo da ON da.empresa_id = de.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                ORDER BY setor ASC
            """)
            setores_disp = [r[0] for r in cursor.fetchall()]

            cursor.execute("""
                SELECT
                    ticker,
                    nome_razao_social,
                    setor,
                    ROUND(volume_financeiro_total / 1e6, 2) AS vol_mi
                FROM dw.vw_mercado_anual
                WHERE ano = %s
                ORDER BY volume_financeiro_total DESC NULLS LAST
                LIMIT 120
            """, (ano_int,))
            tickers_disp = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "volume_mi": r[3],
                }
                for r in cursor.fetchall()
            ]

            # --------------------------------------------------------
            # 1. RESUMO GLOBAL DO RECORTE ATIVO (3 BASES CRUZADAS)
            # --------------------------------------------------------
            where_sf, params_sf = _conds_filtros()
            cursor.execute(f"""
                SELECT
                    COUNT(DISTINCT ticker)                                             AS ativos,
                    COUNT(DISTINCT empresa_id) FILTER (WHERE receita_liquida IS NOT NULL) AS emp_3_bases,
                    COALESCE(SUM(volume_financeiro_total), 0)                          AS vol_total,
                    COALESCE(SUM(quantidade_negocios_total), 0)                        AS neg_total,
                    COALESCE(SUM(titulos_negociados_total), 0)                         AS tit_total,
                    ROUND(AVG(retorno_acumulado_pct) FILTER (
                        WHERE pregoes >= 15 AND retorno_acumulado_pct BETWEEN -90 AND 500
                    ), 2)                                                              AS ret_med,
                    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2)  AS roe_med,
                    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_med,
                    ROUND(AVG(spread_roic_selic_pp) FILTER (
                        WHERE spread_roic_selic_pp BETWEEN -60 AND 100
                    ), 2)                                                              AS spread_med,
                    MAX(selic_media_ano_pct)                                           AS selic_ano,
                    MAX(ipca_acumulado_ano_pct)                                        AS ipca_ano,
                    MAX(dolar_medio_ano)                                               AS dolar_ano
                FROM dw.vw_integrado_3_bases
                WHERE ano = %s {where_sf}
            """, [ano_int] + params_sf)
            rg = cursor.fetchone()
            resumo_global = {
                "ativos_filtrados": rg[0] or 0,
                "empresas_3_bases": rg[1] or 0,
                "volume_total": rg[2],
                "negocios_total": rg[3] or 0,
                "titulos_total": rg[4] or 0,
                "retorno_medio_pct": rg[5],
                "roe_medio_pct": rg[6],
                "roic_medio_pct": rg[7],
                "spread_medio_pp": rg[8],
                "selic_media_pct": rg[9],
                "ipca_acumulado_pct": rg[10],
                "dolar_medio": rg[11],
            }

            # --------------------------------------------------------
            # DASHBOARD 1: DESEMPENHO, LIQUIDEZ & TENDÊNCIA TEMPORAL (B3 x BCB)
            # --------------------------------------------------------
            if gran == "mensal":
                cursor.execute(f"""
                    SELECT
                        ano,
                        mes,
                        ano_mes,
                        ROUND(COALESCE(SUM(volume_financeiro_mes), 0) / 1e9, 2) AS vol_bi,
                        ROUND(COALESCE(SUM(quantidade_negocios_mes), 0) / 1e6, 2) AS neg_mi,
                        ROUND(COALESCE(SUM(titulos_negociados_mes), 0) / 1e9, 2) AS tit_bi,
                        ROUND(AVG(retorno_mensal_pct) FILTER (
                            WHERE pregoes >= 5 AND retorno_mensal_pct BETWEEN -70 AND 150
                        ), 2) AS ret_med,
                        COUNT(DISTINCT ticker) AS ativos
                    FROM dw.vw_mercado_mensal
                    WHERE ano = %s {where_sf}
                    GROUP BY ano, mes, ano_mes
                    ORDER BY ano ASC, mes ASC
                """, [ano_int] + params_sf)
                serie_d1 = [
                    {
                        "periodo": f"{_NOMES_MES_CURTO.get(r[1], str(r[1]))}/{str(r[0])[-2:]}",
                        "ano": r[0],
                        "mes": r[1],
                        "ano_mes": r[2],
                        "volume_bi": r[3],
                        "negocios_mi": r[4],
                        "titulos_bi": r[5],
                        "retorno_medio_pct": r[6],
                        "ativos": r[7],
                    }
                    for r in cursor.fetchall()
                ]
            else:
                where_sf_only = ("WHERE " + where_sf[5:]) if where_sf else ""
                cursor.execute(f"""
                    SELECT
                        ano,
                        ROUND(COALESCE(SUM(volume_financeiro_total), 0) / 1e9, 2) AS vol_bi,
                        ROUND(COALESCE(SUM(quantidade_negocios_total), 0) / 1e6, 2) AS neg_mi,
                        ROUND(COALESCE(SUM(titulos_negociados_total), 0) / 1e9, 2) AS tit_bi,
                        ROUND(AVG(retorno_acumulado_pct) FILTER (
                            WHERE pregoes >= 15 AND retorno_acumulado_pct BETWEEN -90 AND 400
                        ), 2) AS ret_med,
                        COUNT(DISTINCT ticker) AS ativos
                    FROM dw.vw_mercado_anual
                    {where_sf_only}
                    GROUP BY ano
                    ORDER BY ano ASC
                """, params_sf)
                serie_d1 = [
                    {
                        "periodo": str(r[0]),
                        "ano": r[0],
                        "mes": None,
                        "ano_mes": str(r[0]),
                        "volume_bi": r[1],
                        "negocios_mi": r[2],
                        "titulos_bi": r[3],
                        "retorno_medio_pct": r[4],
                        "ativos": r[5],
                    }
                    for r in cursor.fetchall()
                ]

            cursor.execute(f"""
                SELECT
                    ticker,
                    nome_razao_social,
                    setor,
                    preco_inicial,
                    preco_final,
                    preco_medio_ano,
                    retorno_acumulado_pct,
                    volume_financeiro_total,
                    quantidade_negocios_total,
                    titulos_negociados_total,
                    roe_pct,
                    spread_roic_selic_pp
                FROM dw.vw_integrado_3_bases
                WHERE ano = %s
                  AND pregoes >= 15
                  AND retorno_acumulado_pct BETWEEN -90 AND 500
                  {where_sf}
                ORDER BY
                    CASE WHEN volume_financeiro_total >= 50000000 THEN 0 ELSE 1 END,
                    retorno_acumulado_pct DESC NULLS LAST
                LIMIT 15
            """, [ano_int] + params_sf)
            top_d1 = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "preco_inicial": r[3],
                    "preco_final": r[4],
                    "preco_medio": r[5],
                    "retorno_pct": r[6],
                    "volume": r[7],
                    "negocios": r[8],
                    "titulos": r[9],
                    "roe_pct": r[10],
                    "spread_roic_selic_pp": r[11],
                }
                for r in cursor.fetchall()
            ]

            # --------------------------------------------------------
            # DASHBOARD 2: CICLOS MACROECONÔMICOS VS. RETORNO DA BOLSA (BCB x B3)
            # --------------------------------------------------------
            cursor.execute("""
                SELECT
                    ano, mes, ano_mes,
                    selic_media_pct, ipca_mensal_pct, dolar_ptax_medio,
                    ibc_br, saldo_credito_mi, inadimplencia_pct
                FROM dw.vw_macro_mensal
                WHERE ano = %s
                ORDER BY mes ASC
            """, (ano_int,))
            macro_meses_ano = cursor.fetchall()
            if not macro_meses_ano:
                cursor.execute("""
                    SELECT
                        ano, mes, ano_mes,
                        selic_media_pct, ipca_mensal_pct, dolar_ptax_medio,
                        ibc_br, saldo_credito_mi, inadimplencia_pct
                    FROM dw.vw_macro_mensal
                    ORDER BY ano DESC, mes DESC
                    LIMIT 12
                """)
                macro_meses_ano = list(reversed(cursor.fetchall()))

            def _ult_col(rows, idx):
                for row in reversed(rows):
                    if row[idx] is not None:
                        return row[idx]
                return None

            ipca_vals = [r[4] for r in macro_meses_ano if r[4] is not None]
            kpis_macro = {
                "selic_atual": _ult_col(macro_meses_ano, 3),
                "ipca_mensal": _ult_col(macro_meses_ano, 4),
                "ipca_acumulado_ano": round(sum(ipca_vals), 2) if ipca_vals else None,
                "dolar_ptax": _ult_col(macro_meses_ano, 5),
                "ibc_br": _ult_col(macro_meses_ano, 6),
                "saldo_credito_mi": _ult_col(macro_meses_ano, 7),
                "inadimplencia_pct": _ult_col(macro_meses_ano, 8),
            }

            if gran == "mensal":
                cursor.execute(f"""
                    WITH b3_m AS (
                        SELECT
                            ano,
                            mes,
                            ROUND(AVG(retorno_mensal_pct) FILTER (
                                WHERE pregoes >= 5 AND retorno_mensal_pct BETWEEN -70 AND 150
                            ), 2) AS retorno_b3_pct
                        FROM dw.vw_mercado_mensal
                        WHERE ano = %s {where_sf}
                        GROUP BY ano, mes
                    )
                    SELECT
                        mac.ano,
                        mac.mes,
                        mac.ano_mes,
                        b3.retorno_b3_pct,
                        mac.selic_media_pct,
                        mac.ipca_mensal_pct,
                        mac.dolar_ptax_medio,
                        mac.ibc_br,
                        mac.saldo_credito_mi,
                        mac.inadimplencia_pct
                    FROM dw.vw_macro_mensal mac
                    LEFT JOIN b3_m b3 ON b3.ano = mac.ano AND b3.mes = mac.mes
                    WHERE mac.ano = %s
                    ORDER BY mac.mes ASC
                """, [ano_int] + params_sf + [ano_int])
                serie_d2 = [
                    {
                        "periodo": f"{_NOMES_MES_CURTO.get(r[1], str(r[1]))}/{str(r[0])[-2:]}",
                        "ano": r[0],
                        "mes": r[1],
                        "retorno_b3_pct": r[3],
                        "selic_pct": r[4],
                        "ipca_pct": r[5],
                        "dolar_ptax": r[6],
                        "ibc_br": r[7],
                        "saldo_credito_mi": r[8],
                        "inadimplencia_pct": r[9],
                    }
                    for r in cursor.fetchall()
                ]
            else:
                where_sf_only = ("WHERE " + where_sf[5:]) if where_sf else ""
                cursor.execute(f"""
                    WITH b3_a AS (
                        SELECT
                            ano,
                            ROUND(AVG(retorno_acumulado_pct) FILTER (
                                WHERE pregoes >= 15 AND retorno_acumulado_pct BETWEEN -90 AND 400
                            ), 2) AS retorno_b3_pct
                        FROM dw.vw_mercado_anual
                        {where_sf_only}
                        GROUP BY ano
                    ),
                    mac_a AS (
                        SELECT
                            ano,
                            ROUND(AVG(selic_media_pct), 2) AS selic_pct,
                            ROUND(SUM(ipca_mensal_pct), 2) AS ipca_pct,
                            ROUND(AVG(dolar_ptax_medio), 4) AS dolar_ptax,
                            ROUND(AVG(ibc_br), 2) AS ibc_br,
                            ROUND(MAX(saldo_credito_mi), 2) AS saldo_credito_mi,
                            ROUND(AVG(inadimplencia_pct), 2) AS inadimplencia_pct
                        FROM dw.vw_macro_mensal
                        GROUP BY ano
                    )
                    SELECT
                        mac.ano,
                        b3.retorno_b3_pct,
                        mac.selic_pct,
                        mac.ipca_pct,
                        mac.dolar_ptax,
                        mac.ibc_br,
                        mac.saldo_credito_mi,
                        mac.inadimplencia_pct
                    FROM mac_a mac
                    LEFT JOIN b3_a b3 ON b3.ano = mac.ano
                    ORDER BY mac.ano ASC
                """, params_sf)
                serie_d2 = [
                    {
                        "periodo": str(r[0]),
                        "ano": r[0],
                        "mes": None,
                        "retorno_b3_pct": r[1],
                        "selic_pct": r[2],
                        "ipca_pct": r[3],
                        "dolar_ptax": r[4],
                        "ibc_br": r[5],
                        "saldo_credito_mi": r[6],
                        "inadimplencia_pct": r[7],
                    }
                    for r in cursor.fetchall()
                ]

            # --------------------------------------------------------
            # DASHBOARD 3: COMPARATIVO SETORIAL & CRIAÇÃO DE VALOR (B3 x CVM x BCB)
            # --------------------------------------------------------
            cursor.execute("""
                SELECT
                    setor,
                    COUNT(DISTINCT empresa_id) AS qtd_empresas,
                    COUNT(DISTINCT ticker) AS qtd_ativos,
                    ROUND(COALESCE(SUM(volume_financeiro_total), 0) / 1e9, 2) AS volume_b3_bi,
                    ROUND(AVG(retorno_acumulado_pct) FILTER (
                        WHERE pregoes >= 15 AND retorno_acumulado_pct BETWEEN -90 AND 400
                    ), 2) AS retorno_medio_pct,
                    ROUND(COALESCE(SUM(receita_liquida), 0) / 1e9, 2) AS receita_cvm_bi,
                    ROUND(COALESCE(SUM(lucro_liquido), 0) / 1e9, 2) AS lucro_cvm_bi,
                    ROUND(AVG(roe_pct) FILTER (WHERE roe_pct BETWEEN -50 AND 100), 2) AS roe_med,
                    ROUND(AVG(roic_pct) FILTER (WHERE roic_pct BETWEEN -50 AND 100), 2) AS roic_med,
                    ROUND(AVG(margem_ebit_pct) FILTER (WHERE margem_ebit_pct BETWEEN -50 AND 100), 2) AS mg_ebit_med,
                    ROUND(AVG(margem_liquida_pct) FILTER (WHERE margem_liquida_pct BETWEEN -50 AND 100), 2) AS mg_liq_med,
                    ROUND(AVG(spread_roic_selic_pp) FILTER (WHERE spread_roic_selic_pp BETWEEN -60 AND 100), 2) AS spread_med
                FROM dw.vw_integrado_3_bases
                WHERE ano = %s
                GROUP BY setor
                ORDER BY volume_b3_bi DESC NULLS LAST
                LIMIT 12
            """, (ano_int,))
            ranking_setores = [
                {
                    "setor": r[0],
                    "qtd_empresas": r[1],
                    "qtd_ativos": r[2],
                    "volume_b3_bi": r[3],
                    "retorno_medio_pct": r[4],
                    "receita_cvm_bi": r[5],
                    "lucro_cvm_bi": r[6],
                    "roe_medio_pct": r[7],
                    "roic_medio_pct": r[8],
                    "margem_ebit_media_pct": r[9],
                    "margem_liquida_media_pct": r[10],
                    "spread_roic_selic_pp": r[11],
                }
                for r in cursor.fetchall()
            ]

            cursor.execute(f"""
                SELECT
                    ticker,
                    nome_razao_social,
                    setor,
                    ano_fundamento,
                    preco_final,
                    retorno_acumulado_pct,
                    receita_liquida,
                    ebitda,
                    lucro_liquido,
                    divida_liquida,
                    roe_pct,
                    roic_pct,
                    margem_ebit_pct,
                    margem_liquida_pct,
                    spread_roic_selic_pp
                FROM dw.vw_integrado_3_bases
                WHERE ano = %s
                  AND lucro_liquido IS NOT NULL
                  AND roe_pct IS NOT NULL
                  AND roe_pct BETWEEN -50 AND 120
                  {where_sf}
                ORDER BY
                    CASE WHEN volume_financeiro_total >= 50000000 THEN 0 ELSE 1 END,
                    spread_roic_selic_pp DESC NULLS LAST
                LIMIT 15
            """, [ano_int] + params_sf)
            top_criacao_valor = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "ano_fundamento": r[3],
                    "preco_final": r[4],
                    "retorno_pct": r[5],
                    "receita_liquida": r[6],
                    "ebitda": r[7],
                    "lucro_liquido": r[8],
                    "divida_liquida": r[9],
                    "roe_pct": r[10],
                    "roic_pct": r[11],
                    "margem_ebit_pct": r[12],
                    "margem_liquida_pct": r[13],
                    "spread_roic_selic_pp": r[14],
                }
                for r in cursor.fetchall()
            ]

            # --------------------------------------------------------
            # DASHBOARD 4: FUNDAMENTOS CORPORATIVOS, MARGENS & ALAVANCAGEM (CVM x B3)
            # --------------------------------------------------------
            cursor.execute(f"""
                SELECT
                    COUNT(DISTINCT empresa_id)                                              AS empresas_dfp,
                    COALESCE(SUM(receita_liquida), 0)                                       AS receita_total,
                    COALESCE(SUM(ebitda), 0)                                                AS ebitda_total,
                    COALESCE(SUM(lucro_liquido), 0)                                         AS lucro_total,
                    COALESCE(SUM(divida_liquida), 0)                                        AS divida_liq_total,
                    ROUND(AVG(margem_ebit_pct) FILTER (
                        WHERE margem_ebit_pct BETWEEN -50 AND 100
                    ), 2)                                                                   AS mg_ebit_med,
                    ROUND(AVG(margem_liquida_pct) FILTER (
                        WHERE margem_liquida_pct BETWEEN -50 AND 100
                    ), 2)                                                                   AS mg_liq_med,
                    ROUND(AVG(divida_liq_ebitda) FILTER (
                        WHERE divida_liq_ebitda BETWEEN -5 AND 15
                    ), 2)                                                                   AS alavancagem_med
                FROM (
                    SELECT DISTINCT ON (empresa_id)
                        empresa_id, receita_liquida, ebitda, lucro_liquido,
                        divida_liquida, margem_ebit_pct, margem_liquida_pct, divida_liq_ebitda
                    FROM dw.vw_integrado_3_bases
                    WHERE ano = %s AND receita_liquida IS NOT NULL {where_sf}
                    ORDER BY empresa_id, volume_financeiro_total DESC NULLS LAST
                ) dedup
            """, [ano_int] + params_sf)
            kf = cursor.fetchone()
            kpis_fundamentos = {
                "empresas_dfp": kf[0] or 0,
                "receita_total": kf[1],
                "ebitda_total": kf[2],
                "lucro_total": kf[3],
                "divida_liq_total": kf[4],
                "margem_ebit_media_pct": kf[5],
                "margem_liquida_media_pct": kf[6],
                "alavancagem_media_x": kf[7],
            }

            where_sf_only = ("WHERE " + where_sf[5:]) if where_sf else ""
            cursor.execute(f"""
                SELECT
                    ano,
                    COUNT(DISTINCT empresa_id)                         AS empresas_dfp,
                    ROUND(COALESCE(SUM(receita_liquida), 0) / 1e9, 2)  AS receita_bi,
                    ROUND(COALESCE(SUM(ebitda), 0) / 1e9, 2)           AS ebitda_bi,
                    ROUND(COALESCE(SUM(lucro_liquido), 0) / 1e9, 2)    AS lucro_bi,
                    ROUND(AVG(margem_ebit_pct) FILTER (
                        WHERE margem_ebit_pct BETWEEN -50 AND 100
                    ), 2)                                              AS mg_ebit_med,
                    ROUND(AVG(margem_liquida_pct) FILTER (
                        WHERE margem_liquida_pct BETWEEN -50 AND 100
                    ), 2)                                              AS mg_liq_med
                FROM dw.vw_fundamentos_kpis
                {where_sf_only}
                GROUP BY ano
                HAVING COUNT(DISTINCT empresa_id) >= 15
                ORDER BY ano ASC
            """, params_sf)
            evolucao_fundamentos = [
                {
                    "ano": r[0],
                    "empresas_dfp": r[1],
                    "receita_bi": r[2],
                    "ebitda_bi": r[3],
                    "lucro_bi": r[4],
                    "margem_ebit_pct": r[5],
                    "margem_liquida_pct": r[6],
                }
                for r in cursor.fetchall()
            ]

            cursor.execute(f"""
                SELECT * FROM (
                    SELECT DISTINCT ON (empresa_id)
                        ticker,
                        nome_razao_social,
                        setor,
                        ano_fundamento,
                        receita_liquida,
                        ebit,
                        ebitda,
                        lucro_liquido,
                        divida_liquida,
                        divida_liq_ebitda,
                        margem_ebit_pct,
                        margem_liquida_pct,
                        roe_pct
                    FROM dw.vw_integrado_3_bases
                    WHERE ano = %s
                      AND lucro_liquido IS NOT NULL
                      AND receita_liquida > 0
                      {where_sf}
                    ORDER BY empresa_id, volume_financeiro_total DESC NULLS LAST
                ) dedup
                ORDER BY lucro_liquido DESC NULLS LAST
                LIMIT 15
            """, [ano_int] + params_sf)
            top_eficiencia = [
                {
                    "ticker": r[0],
                    "empresa": r[1],
                    "setor": r[2],
                    "ano_fundamento": r[3],
                    "receita_liquida": r[4],
                    "ebit": r[5],
                    "ebitda": r[6],
                    "lucro_liquido": r[7],
                    "divida_liquida": r[8],
                    "divida_liq_ebitda": r[9],
                    "margem_ebit_pct": r[10],
                    "margem_liquida_pct": r[11],
                    "roe_pct": r[12],
                }
                for r in cursor.fetchall()
            ]

            # --------------------------------------------------------
            # DASHBOARD 5: RAIO-X INDIVIDUAL DE COMPANHIA & DRILL-DOWN POR TICKER
            # --------------------------------------------------------
            cursor.execute("""
                SELECT da.ticker, da.empresa_id, de.nome_razao_social, de.cnpj,
                       COALESCE(ds.setor, 'Não Classificado')
                FROM dw.dim_ativo da
                JOIN dw.dim_empresa de ON de.empresa_id = da.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                WHERE UPPER(da.ticker) = UPPER(%s)
                LIMIT 1
            """, (ticker_limpo,))
            row_tk = cursor.fetchone()
            if not row_tk and top_d1:
                ticker_limpo = top_d1[0]["ticker"]
                cursor.execute("""
                    SELECT da.ticker, da.empresa_id, de.nome_razao_social, de.cnpj,
                           COALESCE(ds.setor, 'Não Classificado')
                    FROM dw.dim_ativo da
                    JOIN dw.dim_empresa de ON de.empresa_id = da.empresa_id
                    LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                    WHERE UPPER(da.ticker) = UPPER(%s)
                    LIMIT 1
                """, (ticker_limpo,))
                row_tk = cursor.fetchone()

            raio_x = {
                "perfil": None,
                "serie_preco_macro": [],
                "historico_fundamentos": [],
            }
            if row_tk:
                tk_ok, emp_id_ok, emp_nome, emp_cnpj, emp_setor = row_tk
                cursor.execute("""
                    SELECT
                        ano, preco_final, preco_medio_ano, retorno_acumulado_pct,
                        volume_financeiro_total, quantidade_negocios_total,
                        ano_fundamento, receita_liquida, ebitda, lucro_liquido,
                        divida_liquida, roe_pct, roic_pct, margem_ebit_pct,
                        margem_liquida_pct, spread_roic_selic_pp, divida_liq_ebitda
                    FROM dw.vw_integrado_3_bases
                    WHERE ticker = %s
                    ORDER BY CASE WHEN ano = %s THEN 0 ELSE 1 END, ano DESC
                    LIMIT 1
                """, (tk_ok, ano_int))
                snap = cursor.fetchone()
                raio_x["perfil"] = {
                    "ticker": tk_ok,
                    "empresa": emp_nome,
                    "cnpj": emp_cnpj,
                    "setor": emp_setor,
                    "ano_referencia": snap[0] if snap else ano_int,
                    "preco_final": snap[1] if snap else None,
                    "preco_medio": snap[2] if snap else None,
                    "retorno_ano_pct": snap[3] if snap else None,
                    "volume_ano": snap[4] if snap else None,
                    "negocios_ano": snap[5] if snap else None,
                    "ano_fundamento": snap[6] if snap else None,
                    "receita_liquida": snap[7] if snap else None,
                    "ebitda": snap[8] if snap else None,
                    "lucro_liquido": snap[9] if snap else None,
                    "divida_liquida": snap[10] if snap else None,
                    "roe_pct": snap[11] if snap else None,
                    "roic_pct": snap[12] if snap else None,
                    "margem_ebit_pct": snap[13] if snap else None,
                    "margem_liquida_pct": snap[14] if snap else None,
                    "spread_roic_selic_pp": snap[15] if snap else None,
                    "divida_liq_ebitda": snap[16] if snap else None,
                }

                if gran == "mensal":
                    cursor.execute("""
                        SELECT
                            m.ano, m.mes, m.preco_final, m.preco_medio_mes,
                            m.retorno_mensal_pct,
                            ROUND(COALESCE(m.volume_financeiro_mes, 0) / 1e6, 2) AS vol_mi,
                            mac.selic_media_pct, mac.dolar_ptax_medio
                        FROM dw.vw_mercado_mensal m
                        LEFT JOIN dw.vw_macro_mensal mac ON mac.ano = m.ano AND mac.mes = m.mes
                        WHERE m.ticker = %s AND m.ano = %s
                        ORDER BY m.mes ASC
                    """, (tk_ok, ano_int))
                    raio_x["serie_preco_macro"] = [
                        {
                            "periodo": f"{_NOMES_MES_CURTO.get(r[1], str(r[1]))}/{str(r[0])[-2:]}",
                            "fechamento": r[2],
                            "preco_medio": r[3],
                            "retorno_pct": r[4],
                            "volume_mi": r[5],
                            "selic_pct": r[6],
                            "dolar_ptax": r[7],
                        }
                        for r in cursor.fetchall()
                    ]
                else:
                    cursor.execute("""
                        WITH mac_a AS (
                            SELECT ano,
                                   ROUND(AVG(selic_media_pct), 2) AS selic_pct,
                                   ROUND(AVG(dolar_ptax_medio), 4) AS dolar_ptax
                            FROM dw.vw_macro_mensal
                            GROUP BY ano
                        )
                        SELECT
                            m.ano, m.preco_final, m.preco_medio_ano,
                            m.retorno_acumulado_pct,
                            ROUND(COALESCE(m.volume_financeiro_total, 0) / 1e6, 2) AS vol_mi,
                            mac.selic_pct, mac.dolar_ptax
                        FROM dw.vw_mercado_anual m
                        LEFT JOIN mac_a mac ON mac.ano = m.ano
                        WHERE m.ticker = %s
                        ORDER BY m.ano ASC
                    """, (tk_ok,))
                    raio_x["serie_preco_macro"] = [
                        {
                            "periodo": str(r[0]),
                            "fechamento": r[1],
                            "preco_medio": r[2],
                            "retorno_pct": r[3],
                            "volume_mi": r[4],
                            "selic_pct": r[5],
                            "dolar_ptax": r[6],
                        }
                        for r in cursor.fetchall()
                    ]

                cursor.execute("""
                    WITH mac_a AS (
                        SELECT ano, ROUND(AVG(selic_media_pct), 2) AS selic_ano
                        FROM dw.vw_macro_mensal
                        GROUP BY ano
                    )
                    SELECT
                        f.ano,
                        f.receita_liquida,
                        f.ebit,
                        f.ebitda,
                        f.lucro_liquido,
                        f.divida_liquida,
                        f.patrimonio_liquido,
                        f.roe_pct,
                        f.roic_pct,
                        f.margem_ebit_pct,
                        f.margem_liquida_pct,
                        mac.selic_ano,
                        CASE
                            WHEN f.roic_pct IS NOT NULL AND mac.selic_ano IS NOT NULL
                            THEN ROUND(f.roic_pct - mac.selic_ano, 2)
                            ELSE NULL
                        END AS spread_pp
                    FROM dw.vw_fundamentos_kpis f
                    LEFT JOIN mac_a mac ON mac.ano = f.ano
                    WHERE f.empresa_id = %s
                    ORDER BY f.ano DESC
                    LIMIT 12
                """, (emp_id_ok,))
                raio_x["historico_fundamentos"] = [
                    {
                        "ano": r[0],
                        "receita_liquida": r[1],
                        "ebit": r[2],
                        "ebitda": r[3],
                        "lucro_liquido": r[4],
                        "divida_liquida": r[5],
                        "patrimonio_liquido": r[6],
                        "roe_pct": r[7],
                        "roic_pct": r[8],
                        "margem_ebit_pct": r[9],
                        "margem_liquida_pct": r[10],
                        "selic_media_pct": r[11],
                        "spread_roic_selic_pp": r[12],
                    }
                    for r in cursor.fetchall()
                ]

            return {
                "filtros_aplicados": {
                    "granularidade": gran,
                    "ano": ano_int,
                    "setor": setor_limpo,
                    "ticker": raio_x["perfil"]["ticker"] if raio_x["perfil"] else ticker_limpo,
                },
                "filtros_disponiveis": {
                    "anos": anos_disp,
                    "setores": setores_disp,
                    "tickers_destaque": tickers_disp,
                },
                "resumo_global": resumo_global,
                "d1_mercado_temporal": {
                    "granularidade": gran,
                    "serie_temporal": serie_d1,
                    "top_ativos": top_d1,
                },
                "d2_macro_ciclos": {
                    "granularidade": gran,
                    "kpis_macro": kpis_macro,
                    "serie_cruzada": serie_d2,
                },
                "d3_setores_valor": {
                    "ranking_setores": ranking_setores,
                    "top_criacao_valor": top_criacao_valor,
                },
                "d4_fundamentos_eficiencia": {
                    "kpis_fundamentos": kpis_fundamentos,
                    "evolucao_anual": evolucao_fundamentos,
                    "top_eficiencia": top_eficiencia,
                },
                "d5_raio_x_ativo": raio_x,
            }
    finally:
        conexao.close()


def _aliquota_ir_renda_fixa(dias_corridos):
    """Tabela regressiva oficial de IR de Renda Fixa no Brasil."""
    if dias_corridos <= 180:
        return 0.225
    if dias_corridos <= 360:
        return 0.20
    if dias_corridos <= 720:
        return 0.175
    return 0.15


def simular_investimento_ativo(
    ticker="WEGE3",
    data_compra="2020-03-23",
    data_venda="2025-12-30",
    valor_investido=10000.0,
    taxa_b3_pct=0.03,
    corretagem_brl=0.0,
    aplicar_isencao_ir_20k=False,
):
    """Simula um investimento histórico em qualquer ação brasileira da B3 entre duas datas
    (2016-2026), cruzando B3 (cotações diárias + dividendos) x BCB (Selic composta, IPCA
    acumulado e Dólar PTAX) x CVM (fundamentos DFP no período) e calculando o lucro líquido
    nominal e real do investidor após todas as taxas e impostos."""
    garantir_views_bi()

    tk_busca = (ticker or "WEGE3").strip().upper()
    try:
        dt_compra_req = date.fromisoformat(str(data_compra).strip()[:10])
        dt_venda_req = date.fromisoformat(str(data_venda).strip()[:10])
    except ValueError as exc:
        raise ValueError("Datas inválidas. Utilize o formato AAAA-MM-DD.") from exc

    if dt_compra_req >= dt_venda_req:
        raise ValueError("A data de compra deve ser anterior à data de venda.")

    capital = float(valor_investido or 10000.0)
    if capital <= 0:
        raise ValueError("O valor investido deve ser maior que zero.")

    taxa_b3 = max(0.0, float(taxa_b3_pct if taxa_b3_pct is not None else 0.03)) / 100.0
    corretagem = max(0.0, float(corretagem_brl or 0.0))

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            # 1. Resolve ativo e intervalo disponível no DW
            cursor.execute("""
                SELECT
                    da.ativo_id,
                    da.ticker,
                    da.empresa_id,
                    de.nome_razao_social,
                    de.cnpj,
                    COALESCE(ds.setor, 'Não Classificado') AS setor,
                    MIN(dd.data_completa)                  AS primeira_data,
                    MAX(dd.data_completa)                  AS ultima_data
                FROM dw.dim_ativo da
                JOIN dw.dim_empresa de ON de.empresa_id = da.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                JOIN dw.fact_mercado fm ON fm.ativo_id = da.ativo_id
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE UPPER(da.ticker) = UPPER(%s)
                GROUP BY da.ativo_id, da.ticker, da.empresa_id, de.nome_razao_social, de.cnpj, ds.setor
                LIMIT 1
            """, (tk_busca,))
            info_atv = cursor.fetchone()
            if not info_atv:
                raise LookupError(f"Ativo '{tk_busca}' não encontrado no Data Warehouse.")

            ativo_id, tk_ok, empresa_id, emp_nome, emp_cnpj, emp_setor, dt_min_atv, dt_max_atv = info_atv

            # Lista completa de ativos para autocomplete no frontend
            cursor.execute("""
                SELECT
                    da.ticker,
                    de.nome_razao_social,
                    COALESCE(ds.setor, 'Não Classificado') AS setor
                FROM dw.dim_ativo da
                JOIN dw.dim_empresa de ON de.empresa_id = da.empresa_id
                LEFT JOIN dw.dim_setor ds ON ds.setor_id = de.setor_id
                ORDER BY da.ticker ASC
            """)
            catalogo_ativos = [
                {"ticker": r[0], "empresa": r[1], "setor": r[2]}
                for r in cursor.fetchall()
            ]

            # 2. Cotações diárias B3 no intervalo
            cursor.execute("""
                SELECT
                    dd.data_completa,
                    fm.preco_abertura,
                    fm.preco_maximo,
                    fm.preco_minimo,
                    fm.preco_fechamento,
                    fm.preco_medio,
                    fm.volume_financeiro
                FROM dw.fact_mercado fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE fm.ativo_id = %s
                  AND dd.data_completa BETWEEN %s AND %s
                  AND fm.preco_fechamento > 0
                ORDER BY dd.data_completa ASC
            """, (ativo_id, dt_compra_req, dt_venda_req))
            cotacoes = cursor.fetchall()

            if len(cotacoes) < 2:
                raise LookupError(
                    f"O ativo {tk_ok} possui menos de 2 pregões entre {dt_compra_req} e {dt_venda_req}. "
                    f"Período disponível no DW para {tk_ok}: {dt_min_atv} até {dt_max_atv}."
                )

            dt_compra_ef = cotacoes[0][0]
            dt_venda_ef = cotacoes[-1][0]
            preco_compra = float(cotacoes[0][4])
            preco_venda = float(cotacoes[-1][4])
            dias_corridos = max(1, (dt_venda_ef - dt_compra_ef).days)
            pregoes_periodo = len(cotacoes)

            # 3. Custos operacionais (B3 + corretagem) e compra das ações
            taxa_b3_compra = capital * taxa_b3
            capital_efetivo_compra = max(0.01, capital - taxa_b3_compra - corretagem)
            qtd_acoes = capital_efetivo_compra / preco_compra
            valor_bruto_final = qtd_acoes * preco_venda
            taxa_b3_venda = valor_bruto_final * taxa_b3

            # Proventos (se registrados em dw.fact_dividendos)
            proventos_totais = 0.0
            if _tabela_dw_existe(cursor, "fact_dividendos"):
                cursor.execute("""
                    SELECT COALESCE(SUM(fd.valor_por_acao), 0)
                    FROM dw.fact_dividendos fd
                    LEFT JOIN dw.dim_data dd_c ON dd_c.data_id = fd.data_com_id
                    LEFT JOIN dw.dim_data dd_p ON dd_p.data_id = fd.data_pagamento_id
                    WHERE fd.ativo_id = %s
                      AND COALESCE(dd_c.data_completa, dd_p.data_completa) BETWEEN %s AND %s
                """, (ativo_id, dt_compra_ef, dt_venda_ef))
                prov_por_acao = float(cursor.fetchone()[0] or 0)
                proventos_totais = prov_por_acao * qtd_acoes

            # Cálculo de IR (15% swing trade sobre ganho de capital líquido de taxas)
            lucro_antes_ir = valor_bruto_final - capital - taxa_b3_venda - corretagem
            isento_ir = bool(aplicar_isencao_ir_20k) and valor_bruto_final <= 20000.0
            aliquota_ir_acoes = 0.0 if isento_ir else 0.15
            ir_acoes_brl = max(0.0, lucro_antes_ir) * aliquota_ir_acoes

            total_taxas_b3 = taxa_b3_compra + taxa_b3_venda
            total_corretagem = corretagem * 2.0
            total_custos_impostos = total_taxas_b3 + total_corretagem + ir_acoes_brl

            valor_liquido_final = valor_bruto_final + proventos_totais - taxa_b3_venda - corretagem - ir_acoes_brl
            lucro_bruto_brl = valor_bruto_final + proventos_totais - capital
            retorno_bruto_pct = ((valor_bruto_final + proventos_totais) / capital - 1.0) * 100.0
            lucro_liquido_nominal_brl = valor_liquido_final - capital
            retorno_liquido_nominal_pct = (valor_liquido_final / capital - 1.0) * 100.0

            # 4. Cruzamento BCB: Selic diária, IPCA mensal e Dólar PTAX
            # 4A. Selic (último valor conhecido <= dt_compra_ef + série diária)
            cursor.execute("""
                SELECT fm.selic_meta
                FROM dw.fact_macro fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE dd.data_completa <= %s AND fm.selic_meta IS NOT NULL
                ORDER BY dd.data_completa DESC
                LIMIT 1
            """, (dt_compra_ef,))
            r_selic_ini = cursor.fetchone()
            selic_corrente = float(r_selic_ini[0]) if r_selic_ini else 10.5

            cursor.execute("""
                SELECT dd.data_completa, fm.selic_meta, fm.taxa_cambio_dolar
                FROM dw.fact_macro fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE dd.data_completa BETWEEN %s AND %s
                ORDER BY dd.data_completa ASC
            """, (dt_compra_ef, dt_venda_ef))
            macro_por_data = {}
            for dt_m, sel_m, dol_m in cursor.fetchall():
                macro_por_data[dt_m] = (
                    float(sel_m) if sel_m is not None else None,
                    float(dol_m) if dol_m is not None else None,
                )

            # 4B. IPCA mensal no intervalo
            cursor.execute("""
                SELECT ano, mes, ipca_mensal_pct
                FROM dw.vw_macro_mensal
                WHERE (ano > %s OR (ano = %s AND mes >= %s))
                  AND (ano < %s OR (ano = %s AND mes <= %s))
                ORDER BY ano ASC, mes ASC
            """, (
                dt_compra_ef.year, dt_compra_ef.year, dt_compra_ef.month,
                dt_venda_ef.year, dt_venda_ef.year, dt_venda_ef.month,
            ))
            ipca_mapa = {
                (int(r[0]), int(r[1])): float(r[2])
                for r in cursor.fetchall()
                if r[2] is not None
            }

            def _fator_ipca_ate(dt_alvo):
                if dt_alvo <= dt_compra_ef:
                    return 1.0
                fator = 1.0
                y, m = dt_compra_ef.year, dt_compra_ef.month
                while (y < dt_alvo.year) or (y == dt_alvo.year and m <= dt_alvo.month):
                    taxa_m = ipca_mapa.get((y, m), 0.0) / 100.0
                    dias_mes = calendar.monthrange(y, m)[1]
                    ini_d = dt_compra_ef.day if (y == dt_compra_ef.year and m == dt_compra_ef.month) else 1
                    fim_d = dt_alvo.day if (y == dt_alvo.year and m == dt_alvo.month) else dias_mes
                    fracao = max(0.0, min(1.0, (fim_d - ini_d + 1) / dias_mes))
                    if taxa_m != 0.0 and fracao > 0.0:
                        fator *= (1.0 + taxa_m) ** fracao
                    m += 1
                    if m > 12:
                        m = 1
                        y += 1
                return fator

            # 4C. Dólar PTAX na compra e na venda
            cursor.execute("""
                SELECT fm.taxa_cambio_dolar
                FROM dw.fact_macro fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE dd.data_completa <= %s AND fm.taxa_cambio_dolar IS NOT NULL
                ORDER BY dd.data_completa DESC
                LIMIT 1
            """, (dt_compra_ef,))
            r_dol_ini = cursor.fetchone()
            cursor.execute("""
                SELECT fm.taxa_cambio_dolar
                FROM dw.fact_macro fm
                JOIN dw.dim_data dd ON dd.data_id = fm.data_id
                WHERE dd.data_completa <= %s AND fm.taxa_cambio_dolar IS NOT NULL
                ORDER BY dd.data_completa DESC
                LIMIT 1
            """, (dt_venda_ef,))
            r_dol_fim = cursor.fetchone()
            dolar_compra = float(r_dol_ini[0]) if r_dol_ini else None
            dolar_venda = float(r_dol_fim[0]) if r_dol_fim else None

            # 5. Construção da curva diária (Patrimônio B3 x Selic x IPCA) + risco (Drawdown e Volatilidade)
            fator_selic = 1.0
            pico_patrimonio = capital
            data_pico = dt_compra_ef
            vale_patrimonio = capital
            data_vale = dt_compra_ef
            max_drawdown = 0.0
            retornos_diarios = []
            preco_anterior = None
            pontos_completos = []

            for idx, row in enumerate(cotacoes):
                dt_c = row[0]
                px = float(row[4])
                if dt_c in macro_por_data and macro_por_data[dt_c][0] is not None:
                    selic_corrente = macro_por_data[dt_c][0]

                if idx > 0:
                    fator_selic *= (1.0 + selic_corrente / 100.0) ** (1.0 / 252.0)
                    if preco_anterior and preco_anterior > 0:
                        retornos_diarios.append((px / preco_anterior) - 1.0)
                preco_anterior = px

                patr_b3 = qtd_acoes * px
                if patr_b3 > pico_patrimonio:
                    pico_patrimonio = patr_b3
                    data_pico = dt_c
                if patr_b3 < vale_patrimonio:
                    vale_patrimonio = patr_b3
                    data_vale = dt_c
                dd_atual = (patr_b3 / pico_patrimonio - 1.0) * 100.0
                if dd_atual < max_drawdown:
                    max_drawdown = dd_atual

                pontos_completos.append((dt_c, px, patr_b3, capital * fator_selic))

            # Volatilidade anualizada
            vol_anual_pct = None
            if len(retornos_diarios) >= 2:
                media_r = sum(retornos_diarios) / len(retornos_diarios)
                var_r = sum((r - media_r) ** 2 for r in retornos_diarios) / (len(retornos_diarios) - 1)
                vol_anual_pct = round(math.sqrt(var_r) * math.sqrt(252.0) * 100.0, 2)

            # Downsample para ~90 pontos mantendo início e fim exatos
            total_pts = len(pontos_completos)
            if total_pts <= 96:
                indices = list(range(total_pts))
            else:
                passo = (total_pts - 1) / 90.0
                indices = sorted(set([0, total_pts - 1] + [int(round(i * passo)) for i in range(91)]))

            serie_evolucao = []
            for idx in indices:
                dt_c, px, patr_b3, patr_selic = pontos_completos[idx]
                f_ipca = _fator_ipca_ate(dt_c)
                label_dt = (
                    f"{dt_c.day:02d}/{dt_c.month:02d}/{str(dt_c.year)[-2:]}"
                    if dias_corridos <= 400
                    else f"{_NOMES_MES_CURTO.get(dt_c.month, str(dt_c.month))}/{str(dt_c.year)[-2:]}"
                )
                serie_evolucao.append({
                    "data": dt_c.isoformat(),
                    "label": label_dt,
                    "preco": round(px, 2),
                    "patrimonio_b3": round(patr_b3, 2),
                    "patrimonio_selic": round(patr_selic, 2),
                    "capital_ipca": round(capital * f_ipca, 2),
                })

            # Consolidado final Selic, IPCA e Dólar
            fator_ipca_final = _fator_ipca_ate(dt_venda_ef)
            ipca_acumulado_pct = (fator_ipca_final - 1.0) * 100.0
            capital_corrigido_ipca = capital * fator_ipca_final
            perda_inflacionaria_brl = capital_corrigido_ipca - capital
            valor_liquido_real_data_compra = valor_liquido_final / fator_ipca_final
            lucro_liquido_real_brl = valor_liquido_final - capital_corrigido_ipca
            retorno_real_pct = ((valor_liquido_final / capital) / fator_ipca_final - 1.0) * 100.0

            selic_bruto_final = capital * fator_selic
            selic_acumulada_pct = (fator_selic - 1.0) * 100.0
            aliq_ir_rf = _aliquota_ir_renda_fixa(dias_corridos)
            ir_selic_brl = max(0.0, selic_bruto_final - capital) * aliq_ir_rf
            selic_liquido_final = selic_bruto_final - ir_selic_brl
            selic_liquido_pct = (selic_liquido_final / capital - 1.0) * 100.0
            alpha_vs_selic_brl = valor_liquido_final - selic_liquido_final
            alpha_vs_selic_pp = retorno_liquido_nominal_pct - selic_liquido_pct

            # CAGR (taxa anualizada composta)
            anos_frac = dias_corridos / 365.25
            cagr_liquido_pct = (
                ((valor_liquido_final / capital) ** (1.0 / anos_frac) - 1.0) * 100.0
                if anos_frac >= 0.25 and valor_liquido_final > 0
                else None
            )

            # Dólar
            capital_ini_usd = (capital / dolar_compra) if (dolar_compra and dolar_compra > 0) else None
            patr_liq_usd = (valor_liquido_final / dolar_venda) if (dolar_venda and dolar_venda > 0) else None
            var_dolar_pct = (
                ((dolar_venda / dolar_compra) - 1.0) * 100.0
                if (dolar_compra and dolar_venda and dolar_compra > 0)
                else None
            )
            retorno_usd_pct = (
                ((patr_liq_usd / capital_ini_usd) - 1.0) * 100.0
                if (capital_ini_usd and patr_liq_usd and capital_ini_usd > 0)
                else None
            )

            # 6. Fundamentos CVM da empresa durante o período investido
            cursor.execute("""
                SELECT
                    ano, receita_liquida, ebit, ebitda, lucro_liquido,
                    divida_liquida, patrimonio_liquido,
                    roe_pct, roic_pct, margem_ebit_pct, margem_liquida_pct, divida_liq_ebitda
                FROM dw.vw_fundamentos_kpis
                WHERE empresa_id = %s
                  AND ano BETWEEN %s AND %s
                ORDER BY ano ASC
            """, (empresa_id, dt_compra_ef.year, dt_venda_ef.year))
            fundamentos_periodo = [
                {
                    "ano": r[0],
                    "receita_liquida": r[1],
                    "ebit": r[2],
                    "ebitda": r[3],
                    "lucro_liquido": r[4],
                    "divida_liquida": r[5],
                    "patrimonio_liquido": r[6],
                    "roe_pct": r[7],
                    "roic_pct": r[8],
                    "margem_ebit_pct": r[9],
                    "margem_liquida_pct": r[10],
                    "divida_liq_ebitda": r[11],
                }
                for r in cursor.fetchall()
            ]

            return {
                "ativo": {
                    "ticker": tk_ok,
                    "empresa": emp_nome,
                    "cnpj": emp_cnpj,
                    "setor": emp_setor,
                    "primeira_data_dw": dt_min_atv.isoformat(),
                    "ultima_data_dw": dt_max_atv.isoformat(),
                },
                "parametros": {
                    "data_compra_solicitada": dt_compra_req.isoformat(),
                    "data_venda_solicitada": dt_venda_req.isoformat(),
                    "data_compra_efetiva": dt_compra_ef.isoformat(),
                    "data_venda_efetiva": dt_venda_ef.isoformat(),
                    "dias_corridos": dias_corridos,
                    "pregoes": pregoes_periodo,
                    "valor_investido": round(capital, 2),
                    "taxa_b3_pct": round(taxa_b3 * 100.0, 4),
                    "corretagem_brl": round(corretagem, 2),
                    "aliquota_ir_acoes_pct": round(aliquota_ir_acoes * 100.0, 2),
                    "isento_ir_20k_aplicado": isento_ir,
                    "aliquota_ir_selic_pct": round(aliq_ir_rf * 100.0, 2),
                },
                "resultado": {
                    "preco_compra": round(preco_compra, 2),
                    "preco_venda": round(preco_venda, 2),
                    "qtd_acoes": round(qtd_acoes, 4),
                    "valor_bruto_final": round(valor_bruto_final, 2),
                    "proventos_periodo": round(proventos_totais, 2),
                    "taxa_b3_compra_brl": round(taxa_b3_compra, 2),
                    "taxa_b3_venda_brl": round(taxa_b3_venda, 2),
                    "total_taxas_b3_brl": round(total_taxas_b3, 2),
                    "total_corretagem_brl": round(total_corretagem, 2),
                    "ir_acoes_brl": round(ir_acoes_brl, 2),
                    "total_custos_impostos_brl": round(total_custos_impostos, 2),
                    "valor_liquido_final": round(valor_liquido_final, 2),
                    "lucro_bruto_brl": round(lucro_bruto_brl, 2),
                    "retorno_bruto_pct": round(retorno_bruto_pct, 2),
                    "lucro_liquido_nominal_brl": round(lucro_liquido_nominal_brl, 2),
                    "retorno_liquido_nominal_pct": round(retorno_liquido_nominal_pct, 2),
                    "cagr_liquido_pct": round(cagr_liquido_pct, 2) if cagr_liquido_pct is not None else None,
                },
                "correcao_macro": {
                    "ipca_acumulado_pct": round(ipca_acumulado_pct, 2),
                    "capital_corrigido_ipca_brl": round(capital_corrigido_ipca, 2),
                    "perda_inflacionaria_brl": round(perda_inflacionaria_brl, 2),
                    "valor_liquido_real_data_compra_brl": round(valor_liquido_real_data_compra, 2),
                    "lucro_liquido_real_brl": round(lucro_liquido_real_brl, 2),
                    "retorno_real_pct": round(retorno_real_pct, 2),
                    "selic_acumulada_bruta_pct": round(selic_acumulada_pct, 2),
                    "selic_bruto_final_brl": round(selic_bruto_final, 2),
                    "ir_selic_brl": round(ir_selic_brl, 2),
                    "selic_liquido_final_brl": round(selic_liquido_final, 2),
                    "selic_liquido_pct": round(selic_liquido_pct, 2),
                    "alpha_vs_selic_brl": round(alpha_vs_selic_brl, 2),
                    "alpha_vs_selic_pp": round(alpha_vs_selic_pp, 2),
                    "dolar_compra": round(dolar_compra, 4) if dolar_compra is not None else None,
                    "dolar_venda": round(dolar_venda, 4) if dolar_venda is not None else None,
                    "variacao_dolar_pct": round(var_dolar_pct, 2) if var_dolar_pct is not None else None,
                    "capital_inicial_usd": round(capital_ini_usd, 2) if capital_ini_usd is not None else None,
                    "patrimonio_liquido_usd": round(patr_liq_usd, 2) if patr_liq_usd is not None else None,
                    "retorno_liquido_usd_pct": round(retorno_usd_pct, 2) if retorno_usd_pct is not None else None,
                },
                "risco": {
                    "drawdown_max_pct": round(max_drawdown, 2),
                    "volatilidade_anual_pct": vol_anual_pct,
                    "patrimonio_pico_brl": round(pico_patrimonio, 2),
                    "data_pico": data_pico.isoformat(),
                    "patrimonio_vale_brl": round(vale_patrimonio, 2),
                    "data_vale": data_vale.isoformat(),
                },
                "serie_evolucao": serie_evolucao,
                "fundamentos_periodo": fundamentos_periodo,
                "catalogo_ativos": catalogo_ativos,
            }
    finally:
        conexao.close()
