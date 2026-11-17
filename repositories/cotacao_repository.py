from database.conexao import conectar


def listar_cotacoes():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                FROM public.cotacoes
                ORDER BY data DESC
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_cotacao(
    ativo_id,
    data,
    abertura=None,
    maxima=None,
    minima=None,
    fechamento=None,
    volume=None,
    quantidade_negocios=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.cotacoes (
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (ativo_id, data) DO UPDATE SET
                    abertura = EXCLUDED.abertura,
                    maxima = EXCLUDED.maxima,
                    minima = EXCLUDED.minima,
                    fechamento = EXCLUDED.fechamento,
                    volume = EXCLUDED.volume,
                    quantidade_negocios = EXCLUDED.quantidade_negocios
                RETURNING id
            """, (
                ativo_id,
                data,
                abertura,
                maxima,
                minima,
                fechamento,
                volume,
                quantidade_negocios
            ))

            cotacao_id = cursor.fetchone()[0]

        conexao.commit()

        return cotacao_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def listar_cotacoes_por_ativo(ativo_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                FROM public.cotacoes
                WHERE ativo_id = %s
                ORDER BY data
            """, (ativo_id,))

            return cursor.fetchall()

    finally:
        conexao.close()


def obter_ultima_data_cotacao(ativo_id=None):
    """Retorna a maior data (MAX(data)) armazenada em public.cotacoes,
    ou None caso a tabela ainda esteja vazia."""
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            if ativo_id is not None:
                cursor.execute("""
                    SELECT MAX(data)
                    FROM public.cotacoes
                    WHERE ativo_id = %s
                """, (ativo_id,))
            else:
                cursor.execute("""
                    SELECT MAX(data)
                    FROM public.cotacoes
                """)

            resultado = cursor.fetchone()
            return resultado[0] if resultado else None

    finally:
        conexao.close()


def inserir_cotacoes_em_lote(registros_tuplas):
    """Insere ou atualiza (idempotente) uma lista de tuplas em alta velocidade
    usando COPY para tabela temporária + INSERT ... ON CONFLICT DO UPDATE:
    (ativo_id, data, abertura, maxima, minima, fechamento, volume, quantidade_negocios).
    Retorna a quantidade de linhas processadas."""
    if not registros_tuplas:
        return 0

    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                CREATE TEMP TABLE tmp_cotacoes_lote (
                    ativo_id BIGINT,
                    data DATE,
                    abertura NUMERIC(15, 4),
                    maxima NUMERIC(15, 4),
                    minima NUMERIC(15, 4),
                    fechamento NUMERIC(15, 4),
                    volume NUMERIC(22, 2),
                    quantidade_negocios INTEGER
                ) ON COMMIT DROP
            """)
            with cursor.copy("""
                COPY tmp_cotacoes_lote (
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                ) FROM STDIN
            """) as copy:
                for reg in registros_tuplas:
                    copy.write_row(reg)

            cursor.execute("""
                INSERT INTO public.cotacoes (
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                )
                SELECT DISTINCT ON (ativo_id, data)
                    ativo_id,
                    data,
                    abertura,
                    maxima,
                    minima,
                    fechamento,
                    volume,
                    quantidade_negocios
                FROM tmp_cotacoes_lote
                ORDER BY ativo_id, data
                ON CONFLICT (ativo_id, data) DO UPDATE SET
                    abertura = EXCLUDED.abertura,
                    maxima = EXCLUDED.maxima,
                    minima = EXCLUDED.minima,
                    fechamento = EXCLUDED.fechamento,
                    volume = EXCLUDED.volume,
                    quantidade_negocios = EXCLUDED.quantidade_negocios
            """)

        conexao.commit()
        return len(registros_tuplas)

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def listar_cotacoes_filtradas(
    ativo_id=None,
    ticker=None,
    data_inicio=None,
    data_fim=None,
    limite=252
):
    """Lista cotações de public.cotacoes com filtros opcionais de ativo, ticker,
    intervalo de datas e limite de registros."""
    conexao = conectar()

    try:
        condicoes = []
        parametros = []

        if ativo_id is not None:
            condicoes.append("c.ativo_id = %s")
            parametros.append(ativo_id)

        if ticker:
            condicoes.append("UPPER(a.ticker) = UPPER(%s)")
            parametros.append(ticker.strip())

        if data_inicio:
            condicoes.append("c.data >= %s")
            parametros.append(data_inicio)

        if data_fim:
            condicoes.append("c.data <= %s")
            parametros.append(data_fim)

        where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
        limite_int = max(1, min(int(limite or 252), 5000))
        parametros.append(limite_int)

        with conexao.cursor() as cursor:
            cursor.execute(f"""
                SELECT
                    c.id,
                    c.ativo_id,
                    a.ticker,
                    c.data,
                    c.abertura,
                    c.maxima,
                    c.minima,
                    c.fechamento,
                    c.volume,
                    c.quantidade_negocios
                FROM public.cotacoes c
                JOIN public.ativos a ON a.id = c.ativo_id
                {where_sql}
                ORDER BY c.data DESC, a.ticker ASC
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()

    finally:
        conexao.close()
