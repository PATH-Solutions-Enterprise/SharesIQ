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


def listar_indicadores_macro_filtrados(data_inicio=None, data_fim=None, limite=252):
    conexao = conectar()

    try:
        condicoes = []
        parametros = []

        if data_inicio:
            condicoes.append("data >= %s")
            parametros.append(data_inicio)

        if data_fim:
            condicoes.append("data <= %s")
            parametros.append(data_fim)

        where_sql = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
        limite_int = max(1, min(int(limite or 252), 5000))
        parametros.append(limite_int)

        with conexao.cursor() as cursor:
            cursor.execute(f"""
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
                {where_sql}
                ORDER BY data DESC
                LIMIT %s
            """, tuple(parametros))

            return cursor.fetchall()

    finally:
        conexao.close()


def obter_ultimo_indicador_macro():
    """Retorna o registro mais recente de public.indicadores_macro consolidando
    o último valor não-nulo divulgado de cada série (diárias e mensais)."""
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    m.id,
                    m.data,
                    COALESCE(
                        m.selic,
                        (SELECT selic FROM public.indicadores_macro WHERE selic IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS selic,
                    COALESCE(
                        m.ipca,
                        (SELECT ipca FROM public.indicadores_macro WHERE ipca IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS ipca,
                    COALESCE(
                        m.dolar,
                        (SELECT dolar FROM public.indicadores_macro WHERE dolar IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS dolar,
                    COALESCE(
                        m.ibc_br,
                        (SELECT ibc_br FROM public.indicadores_macro WHERE ibc_br IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS ibc_br,
                    COALESCE(
                        m.credito_total,
                        (SELECT credito_total FROM public.indicadores_macro WHERE credito_total IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS credito_total,
                    COALESCE(
                        m.inadimplencia,
                        (SELECT inadimplencia FROM public.indicadores_macro WHERE inadimplencia IS NOT NULL ORDER BY data DESC LIMIT 1)
                    ) AS inadimplencia
                FROM public.indicadores_macro m
                ORDER BY m.data DESC
                LIMIT 1
            """)
            return cursor.fetchone()
    finally:
        conexao.close()


def inserir_indicadores_macro_em_lote(registros_tuplas):
    """Insere ou atualiza em lote (idempotente via ON CONFLICT) uma lista de tuplas:
    (data, selic, ipca, dolar, ibc_br, credito_total, inadimplencia).
    Retorna a quantidade de datas processadas."""
    if not registros_tuplas:
        return 0

    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.executemany("""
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
            """, registros_tuplas)

        conexao.commit()
        return len(registros_tuplas)

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def obter_resumo_indicadores_macro():
    """Retorna estatísticas de preenchimento da tabela public.indicadores_macro."""
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total_datas,
                    MIN(data) AS data_inicial,
                    MAX(data) AS data_final,
                    COUNT(selic) AS qtd_selic,
                    COUNT(ipca) AS qtd_ipca,
                    COUNT(dolar) AS qtd_dolar,
                    COUNT(ibc_br) AS qtd_ibc_br,
                    COUNT(credito_total) AS qtd_credito_total,
                    COUNT(inadimplencia) AS qtd_inadimplencia
                FROM public.indicadores_macro
            """)
            linha = cursor.fetchone()
            return {
                "total_datas": linha[0] or 0,
                "data_inicial": linha[1],
                "data_final": linha[2],
                "preenchimento_por_serie": {
                    "selic": linha[3] or 0,
                    "ipca": linha[4] or 0,
                    "dolar": linha[5] or 0,
                    "ibc_br": linha[6] or 0,
                    "credito_total": linha[7] or 0,
                    "inadimplencia": linha[8] or 0,
                },
            }
    finally:
        conexao.close()


