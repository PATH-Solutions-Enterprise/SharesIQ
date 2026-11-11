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

