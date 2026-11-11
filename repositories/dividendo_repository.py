from database.conexao import conectar


def listar_dividendos():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    ativo_id,
                    data_com,
                    data_pagamento,
                    tipo,
                    valor_por_acao
                FROM public.dividendos
                ORDER BY data_pagamento DESC
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_dividendo(
    ativo_id,
    tipo,
    valor_por_acao,
    data_com=None,
    data_pagamento=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.dividendos (
                    ativo_id,
                    data_com,
                    data_pagamento,
                    tipo,
                    valor_por_acao
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                ativo_id,
                data_com,
                data_pagamento,
                tipo,
                valor_por_acao
            ))

            dividendo_id = cursor.fetchone()[0]

        conexao.commit()

        return dividendo_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def listar_dividendos_por_ativo(ativo_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    ativo_id,
                    data_com,
                    data_pagamento,
                    tipo,
                    valor_por_acao
                FROM public.dividendos
                WHERE ativo_id = %s
                ORDER BY data_pagamento DESC
            """, (ativo_id,))

            return cursor.fetchall()

    finally:
        conexao.close()


def listar_dividendos_por_ticker(ticker):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    d.id,
                    d.ativo_id,
                    a.ticker,
                    d.data_com,
                    d.data_pagamento,
                    d.tipo,
                    d.valor_por_acao
                FROM public.dividendos d
                JOIN public.ativos a ON a.id = d.ativo_id
                WHERE UPPER(a.ticker) = UPPER(%s)
                ORDER BY d.data_pagamento DESC NULLS LAST, d.data_com DESC NULLS LAST
            """, (ticker.strip(),))

            return cursor.fetchall()

    finally:
        conexao.close()
