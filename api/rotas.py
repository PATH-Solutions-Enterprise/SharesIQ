from urllib.parse import parse_qs, urlparse

from api.serializadores import (
    serializar_agregado_setorial_dw,
    serializar_ativo,
    serializar_cotacao,
    serializar_dim_ativo,
    serializar_dim_data,
    serializar_dim_empresa,
    serializar_dim_setor,
    serializar_dividendo,
    serializar_empresa,
    serializar_fact_dividendo,
    serializar_fact_fundamento,
    serializar_fact_macro,
    serializar_fact_mercado,
    serializar_fundamento,
    serializar_indicador_macro,
)
from repositories import (
    ativo_repository,
    cotacao_repository,
    dividendo_repository,
    dw_repository,
    empresa_repository,
    fundamento_repository,
    indicador_macro_repository,
)


class ErroRequisicaoAPI(Exception):
    """Exceção controlada para erros de validação ou recurso não encontrado."""

    def __init__(self, mensagem, status_code=400, detalhes=None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code
        self.detalhes = detalhes


def _param(query_params, chave, padrao=None):
    valores = query_params.get(chave)
    if not valores:
        return padrao
    valor = valores[0].strip()
    return valor if valor != "" else padrao


def _param_int(query_params, chave, padrao=None):
    valor = _param(query_params, chave, None)
    if valor is None:
        return padrao
    try:
        return int(valor)
    except ValueError as exc:
        raise ErroRequisicaoAPI(
            f"O parâmetro '{chave}' deve ser um número inteiro válido (recebido: '{valor}').",
            status_code=400,
        ) from exc


def _param_float(query_params, chave, padrao=None):
    valor = _param(query_params, chave, None)
    if valor is None:
        return padrao
    try:
        return float(valor.replace(",", "."))
    except ValueError as exc:
        raise ErroRequisicaoAPI(
            f"O parâmetro '{chave}' deve ser um número decimal válido (recebido: '{valor}').",
            status_code=400,
        ) from exc


def _exigir_campos(corpo, campos_obrigatorios):
    if not isinstance(corpo, dict):
        raise ErroRequisicaoAPI("O corpo da requisição deve ser um objeto JSON válido.", 400)
    faltantes = [c for c in campos_obrigatorios if corpo.get(c) in (None, "")]
    if faltantes:
        raise ErroRequisicaoAPI(
            f"Campos obrigatórios ausentes: {', '.join(faltantes)}.",
            status_code=400,
            detalhes={"campos_ausentes": faltantes},
        )


def _resolver_ativo(identificador):
    """Resolve um ativo por ID numérico ou por ticker (ex: PETR4)."""
    if identificador.isdigit():
        tupla = ativo_repository.buscar_ativo_por_id(int(identificador))
    else:
        tupla = ativo_repository.buscar_ativo_por_ticker(identificador)
    if not tupla:
        raise ErroRequisicaoAPI(
            f"Ativo '{identificador}' não encontrado no banco de dados.",
            status_code=404,
        )
    return serializar_ativo(tupla)


def gerar_especificacao_openapi():
    """Retorna a especificação OpenAPI 3.1.0 das rotas REST do SharesIQ."""
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "SharesIQ REST API — Inteligência Financeira & Data Warehouse",
            "version": "1.0.0",
            "description": (
                "API REST em Python expondo as tabelas operacionais (schema public: B3, CVM e BCB) "
                "e o Data Warehouse dimensional em Esquema Estrela (schema dw)."
            ),
        },
        "paths": {
            "/api/health": {"get": {"summary": "Status da API, banco PostgreSQL e Data Warehouse"}},
            "/api/empresas": {
                "get": {"summary": "Lista todas as empresas cadastradas (public.empresas)"},
                "post": {"summary": "Cadastra uma nova empresa em public.empresas"},
            },
            "/api/empresas/{id}": {
                "get": {"summary": "Detalhes da empresa, seus ativos listados e fundamentos"}
            },
            "/api/ativos": {
                "get": {"summary": "Lista os ativos negociados na B3 (public.ativos)"},
                "post": {"summary": "Cadastra um novo ativo em public.ativos"},
            },
            "/api/ativos/{ticker}": {
                "get": {"summary": "Visão consolidada do ativo (cadastro, empresa, última cotação, fundamentos e dividendos)"}
            },
            "/api/ativos/{ticker}/cotacoes": {
                "get": {"summary": "Histórico de cotações diárias (OHLCV) de um ativo específico"}
            },
            "/api/ativos/{ticker}/fundamentos": {
                "get": {"summary": "Demonstrações financeiras e indicadores calculados do ativo"}
            },
            "/api/ativos/{ticker}/dividendos": {
                "get": {"summary": "Histórico de proventos (dividendos/JCP) distribuídos pelo ativo"}
            },
            "/api/cotacoes": {
                "get": {"summary": "Consulta cotações em public.cotacoes com filtros (ticker, ativo_id, data_inicio, data_fim, limite)"},
                "post": {"summary": "Insere ou atualiza (upsert) uma cotação diária em public.cotacoes"},
            },
            "/api/fundamentos": {
                "get": {"summary": "Lista fundamentos corporativos de public.fundamentos com indicadores ROE, ROIC e margens"},
                "post": {"summary": "Insere ou atualiza um fundamento trimestral/anual em public.fundamentos"},
            },
            "/api/dividendos": {
                "get": {"summary": "Lista dividendos e JCP de public.dividendos"},
                "post": {"summary": "Registra um provento em public.dividendos"},
            },
            "/api/macro": {
                "get": {"summary": "Série histórica de indicadores macroeconômicos do Banco Central (public.indicadores_macro)"},
                "post": {"summary": "Insere ou atualiza indicadores macroeconômicos para uma data"},
            },
            "/api/macro/atual": {
                "get": {"summary": "Retorna o registro macroeconômico mais recente (Selic, IPCA, Dólar, IBC-Br, Crédito, Inadimplência)"}
            },
            "/api/macro/resumo": {
                "get": {"summary": "Estatísticas de cobertura e preenchimento da base macroeconômica (public.indicadores_macro)"}
            },
            "/api/macro/sincronizar-bcb": {
                "post": {"summary": "Consulta a API SGS do Banco Central e integraliza public.indicadores_macro e dw.fact_macro"}
            },
            "/api/dw/resumo": {
                "get": {"summary": "Resumo executivo e volumetria do Data Warehouse (schema dw)"}
            },
            "/api/dw/mercado": {
                "get": {"summary": "Consulta analítica na tabela fato dw.fact_mercado enriquecida com dim_data, dim_ativo, dim_empresa e dim_setor"}
            },
            "/api/dw/fundamentos": {
                "get": {"summary": "Consulta analítica na tabela fato dw.fact_fundamentos enriquecida com dimensões e indicadores calculados"}
            },
            "/api/dw/dividendos": {
                "get": {"summary": "Consulta analítica na tabela fato dw.fact_dividendos enriquecida com dimensões"}
            },
            "/api/dw/macro": {
                "get": {"summary": "Consulta analítica na tabela fato dw.fact_macro enriquecida com o calendário dimensional dim_data"}
            },
            "/api/dw/setores": {
                "get": {"summary": "Agregação OLAP por setor econômico da B3 (volume financeiro, negócios, preço médio e empresas)"}
            },
            "/api/dw/bi/central": {
                "get": {"summary": "Central unificada de BI com os 5 dashboards cruzados (B3 x CVM x BCB), granularidade anual/mensal e raio-x por ticker"}
            },
            "/api/dw/bi/simulador": {
                "get": {"summary": "Simulador histórico de investimento (2016-2026) por ticker e datas exatas com taxas B3, IR, IPCA, Selic, Dólar e fundamentos CVM"}
            },
            "/api/dw/dimensoes/setores": {"get": {"summary": "Lista a dimensão dw.dim_setor"}},
            "/api/dw/dimensoes/empresas": {"get": {"summary": "Lista a dimensão dw.dim_empresa"}},
            "/api/dw/dimensoes/ativos": {"get": {"summary": "Lista a dimensão dw.dim_ativo"}},
            "/api/dw/dimensoes/datas": {"get": {"summary": "Lista o calendário dimensional dw.dim_data"}},
            "/api/dw/sincronizar": {
                "post": {"summary": "Dispara a sincronização incremental das tabelas public.* para o modelo estrela dw.*"}
            },
        },
    }


def processar_requisicao_api(metodo, caminho_url, corpo_json=None):
    """Roteador central da API REST.

    Retorna uma tupla: (status_code: int, payload_resposta: dict).
    """
    parsed = urlparse(caminho_url)
    caminho = parsed.path.rstrip("/") or "/"
    query = parse_qs(parsed.query, keep_blank_values=False)
    metodo = metodo.upper()

    partes = [p for p in caminho.split("/") if p]
    if not partes or partes[0] != "api":
        raise ErroRequisicaoAPI(f"Rota '{caminho}' fora do namespace '/api'.", status_code=404)

    sub_partes = partes[1:]

    try:
        # ------------------------------------------------------------
        # 1. ÍNDICE DA API, HEALTH CHECK E OPENAPI
        # ------------------------------------------------------------
        if len(sub_partes) == 0 or (len(sub_partes) == 1 and sub_partes[0] == "rotas"):
            if metodo != "GET":
                raise ErroRequisicaoAPI("Método não permitido.", 405)
            espec = gerar_especificacao_openapi()
            return 200, {
                "servico": "SharesIQ REST API",
                "versao": "1.0.0",
                "camadas": ["public (OLTP Operacional)", "dw (OLAP Star Schema Data Warehouse)"],
                "rotas_disponiveis": list(espec["paths"].keys()),
                "documentacao_openapi": "/api/openapi.json",
            }

        if sub_partes == ["openapi.json"]:
            if metodo != "GET":
                raise ErroRequisicaoAPI("Método não permitido.", 405)
            return 200, gerar_especificacao_openapi()

        if sub_partes == ["health"]:
            if metodo != "GET":
                raise ErroRequisicaoAPI("Método não permitido.", 405)
            ult_cotacao = cotacao_repository.obter_ultima_data_cotacao()
            ult_macro = indicador_macro_repository.obter_ultima_data_macro()
            dw_ativo = dw_repository.schema_dw_existe()
            return 200, {
                "status": "ok",
                "banco_conectado": True,
                "schema_public": {
                    "ultima_data_cotacao": ult_cotacao,
                    "ultima_data_macro": ult_macro,
                },
                "schema_dw": {
                    "disponivel": bool(dw_ativo),
                },
            }

        
        # EMPRESAS (public.empresas)
        
        if sub_partes[0] == "empresas":
            if len(sub_partes) == 1:
                if metodo == "GET":
                    setor_filtro = _param(query, "setor")
                    empresas = [serializar_empresa(e) for e in empresa_repository.listar_empresas()]
                    if setor_filtro:
                        empresas = [
                            e for e in empresas
                            if e["setor"] and setor_filtro.lower() in e["setor"].lower()
                        ]
                    return 200, {"total": len(empresas), "dados": empresas}

                if metodo == "POST":
                    _exigir_campos(corpo_json, ["nome"])
                    novo_id = empresa_repository.criar_empresa(
                        nome=corpo_json["nome"],
                        cnpj=corpo_json.get("cnpj"),
                        setor=corpo_json.get("setor"),
                        subsetor=corpo_json.get("subsetor"),
                        segmento=corpo_json.get("segmento"),
                    )
                    criada = serializar_empresa(empresa_repository.buscar_empresa_por_id(novo_id))
                    return 201, {"mensagem": "Empresa cadastrada com sucesso.", "dados": criada}

                raise ErroRequisicaoAPI("Método não permitido.", 405)

            # /api/empresas/{id} [...]
            if not sub_partes[1].isdigit():
                raise ErroRequisicaoAPI("O ID da empresa deve ser numérico.", 400)
            empresa_id = int(sub_partes[1])
            tupla_emp = empresa_repository.buscar_empresa_por_id(empresa_id)
            if not tupla_emp:
                raise ErroRequisicaoAPI(f"Empresa ID {empresa_id} não encontrada.", 404)
            empresa_dict = serializar_empresa(tupla_emp)

            if len(sub_partes) == 2 and metodo == "GET":
                ativos = [
                    serializar_ativo(a)
                    for a in ativo_repository.listar_ativos_por_empresa(empresa_id)
                ]
                fundamentos = [
                    serializar_fundamento(f)
                    for f in fundamento_repository.listar_fundamentos_por_empresa(empresa_id)
                ]
                empresa_dict["ativos"] = ativos
                empresa_dict["fundamentos"] = fundamentos
                return 200, {"dados": empresa_dict}

            if len(sub_partes) == 3 and sub_partes[2] == "ativos" and metodo == "GET":
                ativos = [
                    serializar_ativo(a)
                    for a in ativo_repository.listar_ativos_por_empresa(empresa_id)
                ]
                return 200, {"empresa": empresa_dict, "total": len(ativos), "dados": ativos}

            if len(sub_partes) == 3 and sub_partes[2] == "fundamentos" and metodo == "GET":
                fundamentos = [
                    serializar_fundamento(f)
                    for f in fundamento_repository.listar_fundamentos_por_empresa(empresa_id)
                ]
                return 200, {"empresa": empresa_dict, "total": len(fundamentos), "dados": fundamentos}

        
        # ATIVOS (public.ativos)
        
        if sub_partes[0] == "ativos":
            if len(sub_partes) == 1:
                if metodo == "GET":
                    empresa_id = _param_int(query, "empresa_id")
                    if empresa_id is not None:
                        linhas = ativo_repository.listar_ativos_por_empresa(empresa_id)
                    else:
                        linhas = ativo_repository.listar_ativos()
                    ativos = [serializar_ativo(a) for a in linhas]
                    return 200, {"total": len(ativos), "dados": ativos}

                if metodo == "POST":
                    _exigir_campos(corpo_json, ["empresa_id", "ticker"])
                    novo_id = ativo_repository.obter_ou_criar_ativo(
                        empresa_id=int(corpo_json["empresa_id"]),
                        ticker=str(corpo_json["ticker"]).strip().upper(),
                        isin=corpo_json.get("isin"),
                        tipo=corpo_json.get("tipo", "ACAO"),
                        mercado=corpo_json.get("mercado", "B3"),
                    )
                    criado = serializar_ativo(ativo_repository.buscar_ativo_por_id(novo_id))
                    return 201, {"mensagem": "Ativo registrado com sucesso.", "dados": criado}

                raise ErroRequisicaoAPI("Método não permitido.", 405)

            # /api/ativos/{ticker_ou_id}
            ativo_dict = _resolver_ativo(sub_partes[1])
            ativo_id = ativo_dict["id"]
            ticker = ativo_dict["ticker"]

            if len(sub_partes) == 2 and metodo == "GET":
                cotacoes_recentes = [
                    serializar_cotacao(c)
                    for c in cotacao_repository.listar_cotacoes_filtradas(
                        ativo_id=ativo_id,
                        limite=_param_int(query, "limite_cotacoes", 30),
                    )
                ]
                fundamentos = [
                    serializar_fundamento(f)
                    for f in fundamento_repository.listar_fundamentos_por_empresa(
                        ativo_dict["empresa_id"]
                    )
                ]
                dividendos = [
                    serializar_dividendo(d)
                    for d in dividendo_repository.listar_dividendos_por_ativo(ativo_id)
                ]
                return 200, {
                    "dados": {
                        **ativo_dict,
                        "ultima_cotacao": cotacoes_recentes[0] if cotacoes_recentes else None,
                        "cotacoes_recentes": cotacoes_recentes,
                        "fundamentos": fundamentos,
                        "dividendos": dividendos,
                    }
                }

            if len(sub_partes) == 3 and sub_partes[2] == "cotacoes" and metodo == "GET":
                cotacoes = [
                    serializar_cotacao(c)
                    for c in cotacao_repository.listar_cotacoes_filtradas(
                        ativo_id=ativo_id,
                        data_inicio=_param(query, "data_inicio"),
                        data_fim=_param(query, "data_fim"),
                        limite=_param_int(query, "limite", 252),
                    )
                ]
                return 200, {
                    "ativo": ativo_dict,
                    "total": len(cotacoes),
                    "dados": cotacoes,
                }

            if len(sub_partes) == 3 and sub_partes[2] == "fundamentos" and metodo == "GET":
                fundamentos = [
                    serializar_fundamento(f)
                    for f in fundamento_repository.listar_fundamentos_por_ticker(ticker)
                ]
                return 200, {
                    "ativo": ativo_dict,
                    "total": len(fundamentos),
                    "dados": fundamentos,
                }

            if len(sub_partes) == 3 and sub_partes[2] == "dividendos" and metodo == "GET":
                dividendos = [
                    serializar_dividendo(d)
                    for d in dividendo_repository.listar_dividendos_por_ticker(ticker)
                ]
                return 200, {
                    "ativo": ativo_dict,
                    "total": len(dividendos),
                    "dados": dividendos,
                }

        
        # COTAÇÕES (public.cotacoes)
       
        if sub_partes == ["cotacoes"]:
            if metodo == "GET":
                linhas = cotacao_repository.listar_cotacoes_filtradas(
                    ativo_id=_param_int(query, "ativo_id"),
                    ticker=_param(query, "ticker"),
                    data_inicio=_param(query, "data_inicio"),
                    data_fim=_param(query, "data_fim"),
                    limite=_param_int(query, "limite", 252),
                )
                cotacoes = [serializar_cotacao(c) for c in linhas]
                return 200, {"total": len(cotacoes), "dados": cotacoes}

            if metodo == "POST":
                _exigir_campos(corpo_json, ["ativo_id", "data", "fechamento"])
                cotacao_id = cotacao_repository.criar_cotacao(
                    ativo_id=int(corpo_json["ativo_id"]),
                    data=corpo_json["data"],
                    abertura=corpo_json.get("abertura"),
                    maxima=corpo_json.get("maxima"),
                    minima=corpo_json.get("minima"),
                    fechamento=corpo_json.get("fechamento"),
                    volume=corpo_json.get("volume"),
                    quantidade_negocios=corpo_json.get("quantidade_negocios"),
                )
                return 201, {
                    "mensagem": "Cotação registrada com sucesso.",
                    "id": cotacao_id,
                }

            raise ErroRequisicaoAPI("Método não permitido.", 405)

        
        # FUNDAMENTOS (public.fundamentos)
        
        if sub_partes == ["fundamentos"]:
            if metodo == "GET":
                ticker = _param(query, "ticker")
                empresa_id = _param_int(query, "empresa_id")
                if ticker:
                    linhas = fundamento_repository.listar_fundamentos_por_ticker(ticker)
                elif empresa_id is not None:
                    linhas = fundamento_repository.listar_fundamentos_por_empresa(empresa_id)
                else:
                    linhas = fundamento_repository.listar_fundamentos()
                fundamentos = [serializar_fundamento(f) for f in linhas]
                return 200, {"total": len(fundamentos), "dados": fundamentos}

            if metodo == "POST":
                _exigir_campos(corpo_json, ["empresa_id", "data_referencia"])
                fundamento_id = fundamento_repository.criar_fundamento(
                    empresa_id=int(corpo_json["empresa_id"]),
                    data_referencia=corpo_json["data_referencia"],
                    receita=corpo_json.get("receita"),
                    lucro_liquido=corpo_json.get("lucro_liquido"),
                    ebit=corpo_json.get("ebit"),
                    ebitda=corpo_json.get("ebitda"),
                    ativo_total=corpo_json.get("ativo_total"),
                    passivo_total=corpo_json.get("passivo_total"),
                    patrimonio_liquido=corpo_json.get("patrimonio_liquido"),
                    divida_bruta=corpo_json.get("divida_bruta"),
                    caixa=corpo_json.get("caixa"),
                )
                return 201, {
                    "mensagem": "Fundamento corporativo registrado com sucesso.",
                    "id": fundamento_id,
                }

            raise ErroRequisicaoAPI("Método não permitido.", 405)

        
        # DIVIDENDOS (public.dividendos)
        
        if sub_partes == ["dividendos"]:
            if metodo == "GET":
                ticker = _param(query, "ticker")
                ativo_id = _param_int(query, "ativo_id")
                if ticker:
                    linhas = dividendo_repository.listar_dividendos_por_ticker(ticker)
                elif ativo_id is not None:
                    linhas = dividendo_repository.listar_dividendos_por_ativo(ativo_id)
                else:
                    linhas = dividendo_repository.listar_dividendos()
                dividendos = [serializar_dividendo(d) for d in linhas]
                return 200, {"total": len(dividendos), "dados": dividendos}

            if metodo == "POST":
                _exigir_campos(corpo_json, ["ativo_id", "tipo", "valor_por_acao"])
                div_id = dividendo_repository.criar_dividendo(
                    ativo_id=int(corpo_json["ativo_id"]),
                    tipo=corpo_json["tipo"],
                    valor_por_acao=corpo_json["valor_por_acao"],
                    data_com=corpo_json.get("data_com"),
                    data_pagamento=corpo_json.get("data_pagamento"),
                )
                return 201, {
                    "mensagem": "Provento registrado com sucesso.",
                    "id": div_id,
                }

            raise ErroRequisicaoAPI("Método não permitido.", 405)

        
        # INDICADORES MACRO (public.indicadores_macro)
        
        if sub_partes[0] == "macro":
            if len(sub_partes) == 1:
                if metodo == "GET":
                    linhas = indicador_macro_repository.listar_indicadores_macro_filtrados(
                        data_inicio=_param(query, "data_inicio"),
                        data_fim=_param(query, "data_fim"),
                        limite=_param_int(query, "limite", 252),
                    )
                    indicadores = [serializar_indicador_macro(m) for m in linhas]
                    return 200, {"total": len(indicadores), "dados": indicadores}

                if metodo == "POST":
                    _exigir_campos(corpo_json, ["data"])
                    macro_id = indicador_macro_repository.criar_indicador_macro(
                        data=corpo_json["data"],
                        selic=corpo_json.get("selic"),
                        ipca=corpo_json.get("ipca"),
                        dolar=corpo_json.get("dolar"),
                        ibc_br=corpo_json.get("ibc_br"),
                        credito_total=corpo_json.get("credito_total"),
                        inadimplencia=corpo_json.get("inadimplencia"),
                    )
                    return 201, {
                        "mensagem": "Indicador macroeconômico registrado com sucesso.",
                        "id": macro_id,
                    }

                raise ErroRequisicaoAPI("Método não permitido.", 405)

            if len(sub_partes) == 2 and sub_partes[1] == "sincronizar-bcb":
                if metodo != "POST":
                    raise ErroRequisicaoAPI("Use POST para disparar a sincronização com o BCB.", 405)
                from datetime import date as dt_cls
                from etl.coletar_bcb import integralizar_base_bcb

                corpo = corpo_json if isinstance(corpo_json, dict) else {}
                dt_ini = dt_cls.fromisoformat(corpo["data_inicio"]) if corpo.get("data_inicio") else None
                dt_fim = dt_cls.fromisoformat(corpo["data_final"]) if corpo.get("data_final") else None
                anos = int(corpo.get("anos_historico", 5))
                incremental = bool(corpo.get("modo_incremental", False))

                resultado = integralizar_base_bcb(
                    data_inicial=dt_ini,
                    data_final=dt_fim,
                    anos_historico=anos,
                    modo_incremental=incremental,
                    sincronizar_dw=True,
                )
                return 200, {
                    "mensagem": "Base macroeconômica integralizada via API SGS do Banco Central.",
                    "dados": resultado,
                }

            if len(sub_partes) == 2 and metodo == "GET":
                alvo = sub_partes[1]
                if alvo == "atual":
                    tupla = indicador_macro_repository.obter_ultimo_indicador_macro()
                    if not tupla:
                        return 200, {"dados": None}
                    return 200, {"dados": serializar_indicador_macro(tupla)}

                if alvo == "resumo":
                    return 200, {"dados": indicador_macro_repository.obter_resumo_indicadores_macro()}

                tupla = indicador_macro_repository.buscar_indicador_macro_por_data(alvo)
                if not tupla:
                    raise ErroRequisicaoAPI(
                        f"Nenhum indicador macroeconômico encontrado para a data '{alvo}'.",
                        status_code=404,
                    )
                return 200, {"dados": serializar_indicador_macro(tupla)}

        # ------------------------------------------------------------
        # 8. CAMADA DATA WAREHOUSE (schema dw - Star Schema)
        # ------------------------------------------------------------
        if sub_partes[0] == "dw":
            if len(sub_partes) == 1 or (len(sub_partes) == 2 and sub_partes[1] == "resumo"):
                if metodo != "GET":
                    raise ErroRequisicaoAPI("Método não permitido.", 405)
                resumo = dw_repository.obter_resumo_dw()
                return 200, {"dados": resumo}

            if sub_partes[1:] == ["sincronizar"]:
                if metodo != "POST":
                    raise ErroRequisicaoAPI("Use POST para disparar a sincronização do DW.", 405)
                data_minima = (corpo_json or {}).get("data_minima") if isinstance(corpo_json, dict) else None
                linhas = dw_repository.sincronizar_dw_incremental(data_minima=data_minima)
                resumo = dw_repository.obter_resumo_dw()
                return 200, {
                    "mensagem": "Sincronização incremental do Data Warehouse concluída.",
                    "fatos_mercado_sincronizados": linhas,
                    "resumo_dw": resumo,
                }

            if sub_partes[1:] == ["mercado"] and metodo == "GET":
                linhas = dw_repository.consultar_fact_mercado(
                    ticker=_param(query, "ticker"),
                    setor=_param(query, "setor"),
                    ano=_param_int(query, "ano"),
                    trimestre=_param_int(query, "trimestre"),
                    data_inicio=_param(query, "data_inicio"),
                    data_fim=_param(query, "data_fim"),
                    limite=_param_int(query, "limite", 252),
                )
                fatos = [serializar_fact_mercado(f) for f in linhas]
                return 200, {"camada": "dw.fact_mercado", "total": len(fatos), "dados": fatos}

            if sub_partes[1:] == ["fundamentos"] and metodo == "GET":
                linhas = dw_repository.consultar_fact_fundamentos(
                    ticker=_param(query, "ticker"),
                    empresa_id=_param_int(query, "empresa_id"),
                    ano=_param_int(query, "ano"),
                    limite=_param_int(query, "limite", 100),
                )
                fatos = [serializar_fact_fundamento(f) for f in linhas]
                return 200, {"camada": "dw.fact_fundamentos", "total": len(fatos), "dados": fatos}

            if sub_partes[1:] == ["dividendos"] and metodo == "GET":
                linhas = dw_repository.consultar_fact_dividendos(
                    ticker=_param(query, "ticker"),
                    ativo_id=_param_int(query, "ativo_id"),
                    ano=_param_int(query, "ano"),
                    limite=_param_int(query, "limite", 100),
                )
                fatos = [serializar_fact_dividendo(f) for f in linhas]
                return 200, {"camada": "dw.fact_dividendos", "total": len(fatos), "dados": fatos}

            if sub_partes[1:] == ["macro"] and metodo == "GET":
                linhas = dw_repository.consultar_fact_macro(
                    ano=_param_int(query, "ano"),
                    data_inicio=_param(query, "data_inicio"),
                    data_fim=_param(query, "data_fim"),
                    limite=_param_int(query, "limite", 252),
                )
                fatos = [serializar_fact_macro(f) for f in linhas]
                return 200, {"camada": "dw.fact_macro", "total": len(fatos), "dados": fatos}

            if sub_partes[1:] == ["setores"] and metodo == "GET":
                linhas = dw_repository.consultar_agregado_setorial_dw(
                    ano=_param_int(query, "ano")
                )
                setores = [serializar_agregado_setorial_dw(s) for s in linhas]
                return 200, {"camada": "dw.agregado_setorial", "total": len(setores), "dados": setores}

            if len(sub_partes) == 3 and sub_partes[1] == "bi" and metodo == "GET":
                painel = sub_partes[2]
                if painel == "simulador":
                    isencao_str = (_param(query, "isencao_20k", "false") or "false").lower()
                    try:
                        dados = dw_repository.simular_investimento_ativo(
                            ticker=_param(query, "ticker", "WEGE3"),
                            data_compra=_param(query, "data_compra", "2020-03-23"),
                            data_venda=_param(query, "data_venda", "2025-12-30"),
                            valor_investido=_param_float(query, "valor_investido", 10000.0),
                            taxa_b3_pct=_param_float(query, "taxa_b3_pct", 0.03),
                            corretagem_brl=_param_float(query, "corretagem_brl", 0.0),
                            aplicar_isencao_ir_20k=isencao_str in ("1", "true", "sim", "yes"),
                        )
                    except ValueError as exc:
                        raise ErroRequisicaoAPI(str(exc), status_code=400) from exc
                    except LookupError as exc:
                        raise ErroRequisicaoAPI(str(exc), status_code=404) from exc
                    return 200, {"camada": "dw.simulador_investimento", "dados": dados}
                if painel == "central":
                    dados = dw_repository.obter_bi_central(
                        granularidade=_param(query, "granularidade", "mensal"),
                        ano=_param_int(query, "ano", 2025),
                        setor=_param(query, "setor"),
                        ticker=_param(query, "ticker", "WEGE3"),
                    )
                    return 200, {"camada": "dw.central_bi_5_dashboards", "dados": dados}
                if painel == "mercado":
                    dados = dw_repository.obter_bi_mercado(
                        ano=_param_int(query, "ano", 2025),
                        setor=_param(query, "setor"),
                    )
                    return 200, {"camada": "dw.vw_mercado_anual", "dados": dados}
                if painel == "fundamentos":
                    dados = dw_repository.obter_bi_fundamentos(
                        ano=_param_int(query, "ano", 2024),
                        setor=_param(query, "setor"),
                    )
                    return 200, {"camada": "dw.vw_fundamentos_kpis", "dados": dados}
                if painel == "macro":
                    dados = dw_repository.obter_bi_macro(
                        ano_inicio=_param_int(query, "ano_inicio", 2016),
                    )
                    return 200, {"camada": "dw.vw_macro_mensal", "dados": dados}
                if painel == "integrado":
                    dados = dw_repository.obter_bi_integrado(
                        ano=_param_int(query, "ano", 2024),
                        setor=_param(query, "setor"),
                    )
                    return 200, {"camada": "dw.vw_integrado_3_bases", "dados": dados}

            if len(sub_partes) == 3 and sub_partes[1] == "dimensoes" and metodo == "GET":
                dim = sub_partes[2]
                if dim == "setores":
                    dados = [serializar_dim_setor(s) for s in dw_repository.listar_dim_setores()]
                    return 200, {"dimensao": "dw.dim_setor", "total": len(dados), "dados": dados}
                if dim == "empresas":
                    dados = [serializar_dim_empresa(e) for e in dw_repository.listar_dim_empresas()]
                    return 200, {"dimensao": "dw.dim_empresa", "total": len(dados), "dados": dados}
                if dim == "ativos":
                    dados = [serializar_dim_ativo(a) for a in dw_repository.listar_dim_ativos()]
                    return 200, {"dimensao": "dw.dim_ativo", "total": len(dados), "dados": dados}
                if dim == "datas":
                    dados = [
                        serializar_dim_data(d)
                        for d in dw_repository.listar_dim_datas(
                            ano=_param_int(query, "ano"),
                            limite=_param_int(query, "limite", 252),
                        )
                    ]
                    return 200, {"dimensao": "dw.dim_data", "total": len(dados), "dados": dados}

        raise ErroRequisicaoAPI(f"Endpoint '{caminho}' não encontrado.", status_code=404)

    except ErroRequisicaoAPI as exc:
        return exc.status_code, {
            "erro": exc.mensagem,
            "status": exc.status_code,
            **({"detalhes": exc.detalhes} if exc.detalhes else {}),
        }
    except Exception as exc:
        return 503, {
            "erro": "Falha ao consultar o banco de dados PostgreSQL.",
            "detalhe_tecnico": str(exc),
            "status": 503,
        }
