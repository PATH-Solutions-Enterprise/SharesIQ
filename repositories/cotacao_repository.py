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
    """Insere ou atualiza (idempotente) uma lista de tuplas:
    (ativo_id, data, abertura, maxima, minima, fechamento, volume, quantidade_negocios).
    Retorna a quantidade de linhas processadas."""
    if not registros_tuplas:
        return 0

    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.executemany("""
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
            """, registros_tuplas)

        conexao.commit()
        return len(registros_tuplas)

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()
