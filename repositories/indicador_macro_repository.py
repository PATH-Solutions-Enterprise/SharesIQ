from database.conexao import conectar


def listar_indicadores_macro():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    data,
                    selic,
                    ipca,
                    dolar,
                    ibc_br,
                    credito_total,
                    inadimplencia
                FROM public.indicadores_macro
                ORDER BY data DESC
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_indicador_macro(
    data,
    selic=None,
    ipca=None,
    dolar=None,
    ibc_br=None,
    credito_total=None,
    inadimplencia=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.indicadores_macro (
                    data,
                    selic,
                    ipca,
                    dolar,
                    ibc_br,
                    credito_total,
                    inadimplencia
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                data,
                selic,
                ipca,
                dolar,
                ibc_br,
                credito_total,
                inadimplencia
            ))

            indicador_id = cursor.fetchone()[0]

        conexao.commit()

        return indicador_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def buscar_indicador_macro_por_data(data):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    data,
                    selic,
                    ipca,
                    dolar,
                    ibc_br,
                    credito_total,
                    inadimplencia
                FROM public.indicadores_macro
                WHERE data = %s
            """, (data,))

            return cursor.fetchone()

    finally:
        conexao.close()