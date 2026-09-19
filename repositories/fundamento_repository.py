from database.conexao import conectar


def listar_fundamentos():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    empresa_id,
                    data_referencia,
                    receita,
                    lucro_liquido,
                    ebit,
                    ebitda,
                    ativo_total,
                    passivo_total,
                    patrimonio_liquido,
                    divida_bruta,
                    caixa
                FROM public.fundamentos
                ORDER BY data_referencia DESC
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_fundamento(
    empresa_id,
    data_referencia,
    receita=None,
    lucro_liquido=None,
    ebit=None,
    ebitda=None,
    ativo_total=None,
    passivo_total=None,
    patrimonio_liquido=None,
    divida_bruta=None,
    caixa=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.fundamentos (
                    empresa_id,
                    data_referencia,
                    receita,
                    lucro_liquido,
                    ebit,
                    ebitda,
                    ativo_total,
                    passivo_total,
                    patrimonio_liquido,
                    divida_bruta,
                    caixa
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s
                )
                RETURNING id
            """, (
                empresa_id,
                data_referencia,
                receita,
                lucro_liquido,
                ebit,
                ebitda,
                ativo_total,
                passivo_total,
                patrimonio_liquido,
                divida_bruta,
                caixa
            ))

            fundamento_id = cursor.fetchone()[0]

        conexao.commit()

        return fundamento_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def listar_fundamentos_por_empresa(empresa_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    empresa_id,
                    data_referencia,
                    receita,
                    lucro_liquido,
                    ebit,
                    ebitda,
                    ativo_total,
                    passivo_total,
                    patrimonio_liquido,
                    divida_bruta,
                    caixa
                FROM public.fundamentos
                WHERE empresa_id = %s
                ORDER BY data_referencia DESC
            """, (empresa_id,))

            return cursor.fetchall()

    finally:
        conexao.close()