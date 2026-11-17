from database.conexao import conectar


def listar_empresas():
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    nome,
                    cnpj,
                    setor,
                    subsetor,
                    segmento
                FROM public.empresas
                ORDER BY id
            """)

            return cursor.fetchall()

    finally:
        conexao.close()


def criar_empresa(
    nome,
    cnpj=None,
    setor=None,
    subsetor=None,
    segmento=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.empresas (
                    nome,
                    cnpj,
                    setor,
                    subsetor,
                    segmento
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                nome,
                cnpj,
                setor,
                subsetor,
                segmento
            ))

            empresa_id = cursor.fetchone()[0]

        conexao.commit()

        return empresa_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def obter_ou_criar_empresa_por_nome(
    nome,
    cnpj=None,
    setor=None,
    subsetor=None,
    segmento=None
):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT id
                FROM public.empresas
                WHERE nome = %s
                LIMIT 1
            """, (nome,))
            linha = cursor.fetchone()
            if linha:
                return linha[0]

            cursor.execute("""
                INSERT INTO public.empresas (
                    nome,
                    cnpj,
                    setor,
                    subsetor,
                    segmento
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                nome,
                cnpj,
                setor,
                subsetor,
                segmento
            ))
            empresa_id = cursor.fetchone()[0]

        conexao.commit()
        return empresa_id

    except Exception:
        conexao.rollback()
        raise

    finally:
        conexao.close()


def buscar_empresa_por_id(empresa_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    id,
                    nome,
                    cnpj,
                    setor,
                    subsetor,
                    segmento
                FROM public.empresas
                WHERE id = %s
            """, (empresa_id,))

            return cursor.fetchone()

    finally:
        conexao.close()


def inserir_empresas_cvm_em_lote(registros_tuplas):
    """Insere ou atualiza em lote empresas pelo CNPJ:
    tuplas no formato (nome, cnpj, setor, subsetor, segmento).
    Retorna a quantidade de empresas processadas."""
    if not registros_tuplas:
        return 0

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO public.empresas (
                    nome,
                    cnpj,
                    setor,
                    subsetor,
                    segmento
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (cnpj) DO UPDATE SET
                    nome = EXCLUDED.nome,
                    setor = COALESCE(EXCLUDED.setor, public.empresas.setor),
                    subsetor = COALESCE(EXCLUDED.subsetor, public.empresas.subsetor),
                    segmento = COALESCE(EXCLUDED.segmento, public.empresas.segmento)
            """, registros_tuplas)
        conexao.commit()
        return len(registros_tuplas)
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def obter_mapa_empresas_por_cnpj():
    """Retorna um dicionário {cnpj: id} de todas as empresas com CNPJ cadastrado."""
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT cnpj, id
                FROM public.empresas
                WHERE cnpj IS NOT NULL
            """)
            return {linha[0].strip(): linha[1] for linha in cursor.fetchall() if linha[0]}
    finally:
        conexao.close()


