from pathlib import Path

from database.conexao import conectar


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
