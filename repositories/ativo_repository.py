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


def buscar_ativo_por_ticker(ticker):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    a.id,
                    a.empresa_id,
                    a.ticker,
                    a.isin,
                    a.tipo,
                    a.mercado,
                    a.ativo,
                    e.nome AS empresa_nome,
                    e.cnpj AS empresa_cnpj,
                    e.setor,
                    e.subsetor,
                    e.segmento
                FROM public.ativos a
                JOIN public.empresas e ON e.id = a.empresa_id
                WHERE UPPER(a.ticker) = UPPER(%s)
                LIMIT 1
            """, (ticker.strip(),))

            return cursor.fetchone()

    finally:
        conexao.close()


def buscar_ativo_por_id(ativo_id):
    conexao = conectar()

    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT
                    a.id,
                    a.empresa_id,
                    a.ticker,
                    a.isin,
                    a.tipo,
                    a.mercado,
                    a.ativo,
                    e.nome AS empresa_nome,
                    e.cnpj AS empresa_cnpj,
                    e.setor,
                    e.subsetor,
                    e.segmento
                FROM public.ativos a
                JOIN public.empresas e ON e.id = a.empresa_id
                WHERE a.id = %s
                LIMIT 1
            """, (ativo_id,))

            return cursor.fetchone()

    finally:
        conexao.close()


def inserir_ativos_em_lote(registros_tuplas):
    """Insere ou atualiza em lote ativos pelo ticker:
    tuplas no formato (empresa_id, ticker, isin, tipo, mercado).
    Atualiza empresa_id e isin caso o ticker já exista."""
    if not registros_tuplas:
        return 0

    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO public.ativos (
                    empresa_id,
                    ticker,
                    isin,
                    tipo,
                    mercado
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (ticker) DO UPDATE SET
                    empresa_id = EXCLUDED.empresa_id,
                    isin = COALESCE(EXCLUDED.isin, public.ativos.isin),
                    tipo = EXCLUDED.tipo,
                    mercado = EXCLUDED.mercado
            """, registros_tuplas)
        conexao.commit()
        return len(registros_tuplas)
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def obter_mapa_ativos_por_ticker():
    """Retorna um dicionário {ticker_upper: id} de todos os ativos cadastrados."""
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT UPPER(ticker), id FROM public.ativos")
            return {linha[0].strip(): linha[1] for linha in cursor.fetchall() if linha[0]}
    finally:
        conexao.close()


