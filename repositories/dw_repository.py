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

            # 4. Sincroniza dim_data para todas as datas presentes nas cotações novas
            filtro_sql = "WHERE c.data >= %s" if data_minima else ""
            parametros = (data_minima,) if data_minima else ()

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
                    CAST(TO_CHAR(c.data, 'YYYYMMDD') AS INTEGER) AS data_id,
                    c.data AS data_completa,
                    EXTRACT(YEAR FROM c.data)::SMALLINT AS ano,
                    EXTRACT(QUARTER FROM c.data)::SMALLINT AS trimestre,
                    'T' || EXTRACT(QUARTER FROM c.data)::TEXT AS nome_trimestre,
                    EXTRACT(MONTH FROM c.data)::SMALLINT AS mes,
                    TO_CHAR(c.data, 'TMMonth') AS nome_mes,
                    TO_CHAR(c.data, 'YYYY-MM') AS ano_mes,
                    EXTRACT(DAY FROM c.data)::SMALLINT AS dia,
                    (EXTRACT(DOW FROM c.data)::SMALLINT + 1) AS dia_semana,
                    TO_CHAR(c.data, 'TMDay') AS nome_dia_semana,
                    CASE WHEN EXTRACT(DOW FROM c.data) IN (0, 6) THEN FALSE ELSE TRUE END AS eh_dia_util,
                    CASE WHEN EXTRACT(DOW FROM c.data) IN (0, 6) THEN TRUE ELSE FALSE END AS eh_fim_semana
                FROM public.cotacoes c
                {filtro_sql}
                ON CONFLICT (data_id) DO NOTHING
            """, parametros)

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
                    volume_financeiro,
                    quantidade_negocios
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
                    c.volume,
                    c.quantidade_negocios
                FROM public.cotacoes c
                JOIN public.ativos a ON a.id = c.ativo_id
                JOIN dw.dim_empresa de ON de.empresa_id = a.empresa_id
                {filtro_sql}
                ON CONFLICT (ativo_id, data_id) DO UPDATE SET
                    preco_abertura = EXCLUDED.preco_abertura,
                    preco_maximo = EXCLUDED.preco_maximo,
                    preco_minimo = EXCLUDED.preco_minimo,
                    preco_fechamento = EXCLUDED.preco_fechamento,
                    volume_financeiro = EXCLUDED.volume_financeiro,
                    quantidade_negocios = EXCLUDED.quantidade_negocios
            """, parametros)

            linhas_afetadas = cursor.rowcount

        conexao.commit()
        return linhas_afetadas

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()

