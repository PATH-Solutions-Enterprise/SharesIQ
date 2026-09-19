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