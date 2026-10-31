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
                ON CONFLICT (data) DO UPDATE SET
                    selic = COALESCE(EXCLUDED.selic, public.indicadores_macro.selic),
                    ipca = COALESCE(EXCLUDED.ipca, public.indicadores_macro.ipca),
                    dolar = COALESCE(EXCLUDED.dolar, public.indicadores_macro.dolar),
                    ibc_br = COALESCE(EXCLUDED.ibc_br, public.indicadores_macro.ibc_br),
                    credito_total = COALESCE(EXCLUDED.credito_total, public.indicadores_macro.credito_total),
                    inadimplencia = COALESCE(EXCLUDED.inadimplencia, public.indicadores_macro.inadimplencia)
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


def obter_ultima_data_macro():
    """Retorna a maior data registrada em public.indicadores_macro ou None."""
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT MAX(data)
                FROM public.indicadores_macro
            """)
            resultado = cursor.fetchone()
            return resultado[0] if resultado else None
    finally:
        conexao.close()
