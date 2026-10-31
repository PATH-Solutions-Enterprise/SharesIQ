from database.conexao import conectar


def listar_ativos():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    empresa_id,
                    ticker,
                    isin,
                    tipo,
                    mercado,
                    ativo
                FROM public.ativos
                ORDER BY id
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_ativo(
    empresa_id,
    ticker,
    isin=None,
    tipo="ACAO",
    mercado="B3"
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.ativos (
                    empresa_id,
                    ticker,
                    isin,
                    tipo,
                    mercado
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                empresa_id,
                ticker,
                isin,
                tipo,
                mercado
            ))

            ativo_id = cursor.fetchone()[0]

        conexao.commit()

        return ativo_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def listar_ativos_por_empresa(empresa_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    empresa_id,
                    ticker,
                    isin,
                    tipo,
                    mercado,
                    ativo
                FROM public.ativos
                WHERE empresa_id = %s
                ORDER BY ticker
            """, (empresa_id,))

            return cursor.fetchall()

    finally:
        conexao.close()


def obter_ou_criar_ativo(
    empresa_id,
    ticker,
    isin=None,
    tipo="ACAO",
    mercado="B3"
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.ativos (
                    empresa_id,
                    ticker,
                    isin,
                    tipo,
                    mercado
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (ticker) DO UPDATE SET
                    isin = COALESCE(EXCLUDED.isin, public.ativos.isin)
                RETURNING id
            """, (
                empresa_id,
                ticker,
                isin,
                tipo,
                mercado
            ))

            ativo_id = cursor.fetchone()[0]

        conexao.commit()
        return ativo_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()
