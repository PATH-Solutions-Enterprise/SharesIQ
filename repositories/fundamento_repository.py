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
                ON CONFLICT (empresa_id, data_referencia) DO UPDATE SET
                    receita = COALESCE(EXCLUDED.receita, public.fundamentos.receita),
                    lucro_liquido = COALESCE(EXCLUDED.lucro_liquido, public.fundamentos.lucro_liquido),
                    ebit = COALESCE(EXCLUDED.ebit, public.fundamentos.ebit),
                    ebitda = COALESCE(EXCLUDED.ebitda, public.fundamentos.ebitda),
                    ativo_total = COALESCE(EXCLUDED.ativo_total, public.fundamentos.ativo_total),
                    passivo_total = COALESCE(EXCLUDED.passivo_total, public.fundamentos.passivo_total),
                    patrimonio_liquido = COALESCE(EXCLUDED.patrimonio_liquido, public.fundamentos.patrimonio_liquido),
                    divida_bruta = COALESCE(EXCLUDED.divida_bruta, public.fundamentos.divida_bruta),
                    caixa = COALESCE(EXCLUDED.caixa, public.fundamentos.caixa)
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


def listar_fundamentos_por_ticker(ticker):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    f.id,
                    f.empresa_id,
                    f.data_referencia,
                    f.receita,
                    f.lucro_liquido,
                    f.ebit,
                    f.ebitda,
                    f.ativo_total,
                    f.passivo_total,
                    f.patrimonio_liquido,
                    f.divida_bruta,
                    f.caixa
                FROM public.fundamentos f
                JOIN public.ativos a ON a.empresa_id = f.empresa_id
                WHERE UPPER(a.ticker) = UPPER(%s)
                ORDER BY f.data_referencia DESC
            """, (ticker.strip(),))

            return cursor.fetchall()

    finally:
        conexao.close()


def inserir_fundamentos_em_lote(registros_tuplas):
    """Insere ou atualiza em lote (via ON CONFLICT (empresa_id, data_referencia))
    uma lista de tuplas:
    (empresa_id, data_referencia, receita, lucro_liquido, ebit, ebitda,
     ativo_total, passivo_total, patrimonio_liquido, divida_bruta, caixa).
    Retorna a quantidade de linhas processadas."""
    if not registros_tuplas:
        return 0

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.executemany("""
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
                ON CONFLICT (empresa_id, data_referencia) DO UPDATE SET
                    receita = COALESCE(EXCLUDED.receita, public.fundamentos.receita),
                    lucro_liquido = COALESCE(EXCLUDED.lucro_liquido, public.fundamentos.lucro_liquido),
                    ebit = COALESCE(EXCLUDED.ebit, public.fundamentos.ebit),
                    ebitda = COALESCE(EXCLUDED.ebitda, public.fundamentos.ebitda),
                    ativo_total = COALESCE(EXCLUDED.ativo_total, public.fundamentos.ativo_total),
                    passivo_total = COALESCE(EXCLUDED.passivo_total, public.fundamentos.passivo_total),
                    patrimonio_liquido = COALESCE(EXCLUDED.patrimonio_liquido, public.fundamentos.patrimonio_liquido),
                    divida_bruta = COALESCE(EXCLUDED.divida_bruta, public.fundamentos.divida_bruta),
                    caixa = COALESCE(EXCLUDED.caixa, public.fundamentos.caixa)
            """, registros_tuplas)
        conexao.commit()
        return len(registros_tuplas)
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def obter_resumo_fundamentos():
    """Retorna estatísticas de preenchimento da tabela public.fundamentos."""
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total_registros,
                    COUNT(DISTINCT empresa_id) AS total_empresas,
                    MIN(data_referencia) AS data_inicial,
                    MAX(data_referencia) AS data_final
                FROM public.fundamentos
            """)
            linha = cursor.fetchone()
            return {
                "total_registros": linha[0] or 0,
                "total_empresas_com_fundamentos": linha[1] or 0,
                "data_inicial": linha[2],
                "data_final": linha[3],
            }
    finally:
        conexao.close()

