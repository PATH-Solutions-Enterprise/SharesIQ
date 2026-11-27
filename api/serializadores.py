from datetime import date, datetime
from decimal import Decimal
import json


class CodificadorJSONSharesIQ(json.JSONEncoder):
    """Serializador JSON compatível com tipos retornados pelo PostgreSQL (Decimal, date, datetime)."""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        return super().default(obj)


def _num(valor):
    if valor is None:
        return None
    if isinstance(valor, Decimal):
        return float(valor)
    return valor


def _iso(valor):
    if valor is None:
        return None
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return str(valor)


def _calcular_indicadores_derivados(
    receita,
    lucro_liquido,
    ebit,
    patrimonio_liquido,
    divida_bruta,
    caixa
):
    rec = _num(receita)
    lucro = _num(lucro_liquido)
    eb = _num(ebit)
    pl = _num(patrimonio_liquido)
    div = _num(divida_bruta)
    cx = _num(caixa)

    divida_liquida = None
    if div is not None or cx is not None:
        divida_liquida = round((div or 0.0) - (cx or 0.0), 2)

    roe_pct = None
    if lucro is not None and pl not in (None, 0):
        roe_pct = round((lucro / pl) * 100.0, 2)

    margem_liquida_pct = None
    if lucro is not None and rec not in (None, 0):
        margem_liquida_pct = round((lucro / rec) * 100.0, 2)

    margem_ebit_pct = None
    if eb is not None and rec not in (None, 0):
        margem_ebit_pct = round((eb / rec) * 100.0, 2)

    roic_pct = None
    capital_investido = (pl or 0.0) + (divida_liquida or 0.0)
    if eb is not None and capital_investido > 0:
        roic_pct = round((eb / capital_investido) * 100.0, 2)

    return {
        "divida_liquida": divida_liquida,
        "roe_percentual": roe_pct,
        "roic_percentual": roic_pct,
        "margem_ebit_percentual": margem_ebit_pct,
        "margem_liquida_percentual": margem_liquida_pct,
    }


# ============================================================
# SERIALIZADORES DO SCHEMA OPERACIONAL (PUBLIC)
# ============================================================

def serializar_empresa(tupla):
    if not tupla:
        return None
    return {
        "id": tupla[0],
        "nome": tupla[1],
        "cnpj": tupla[2],
        "setor": tupla[3],
        "subsetor": tupla[4],
        "segmento": tupla[5],
    }


def serializar_ativo(tupla):
    if not tupla:
        return None
    base = {
        "id": tupla[0],
        "empresa_id": tupla[1],
        "ticker": tupla[2],
        "isin": tupla[3],
        "tipo": tupla[4],
        "mercado": tupla[5],
        "ativo": bool(tupla[6]) if tupla[6] is not None else True,
    }
    if len(tupla) >= 12:
        base["empresa"] = {
            "id": tupla[1],
            "nome": tupla[7],
            "cnpj": tupla[8],
            "setor": tupla[9],
            "subsetor": tupla[10],
            "segmento": tupla[11],
        }
    return base


def serializar_cotacao(tupla):
    """Aceita tupla sem ticker (9 ou 11 colunas) ou com ticker (10 ou 12 colunas)."""
    if not tupla:
        return None
    if len(tupla) in (10, 12):
        res = {
            "id": tupla[0],
            "ativo_id": tupla[1],
            "ticker": tupla[2],
            "data": _iso(tupla[3]),
            "abertura": _num(tupla[4]),
            "maxima": _num(tupla[5]),
            "minima": _num(tupla[6]),
            "fechamento": _num(tupla[7]),
            "volume": _num(tupla[8]),
            "quantidade_negocios": tupla[9],
        }
        if len(tupla) >= 12:
            res["preco_medio"] = _num(tupla[10])
            res["quantidade_titulos_negociados"] = tupla[11]
        return res
    res = {
        "id": tupla[0],
        "ativo_id": tupla[1],
        "data": _iso(tupla[2]),
        "abertura": _num(tupla[3]),
        "maxima": _num(tupla[4]),
        "minima": _num(tupla[5]),
        "fechamento": _num(tupla[6]),
        "volume": _num(tupla[7]),
        "quantidade_negocios": tupla[8],
    }
    if len(tupla) >= 11:
        res["preco_medio"] = _num(tupla[9])
        res["quantidade_titulos_negociados"] = tupla[10]
    return res


def serializar_fundamento(tupla):
    if not tupla:
        return None
    derivados = _calcular_indicadores_derivados(
        receita=tupla[3],
        lucro_liquido=tupla[4],
        ebit=tupla[5],
        patrimonio_liquido=tupla[9],
        divida_bruta=tupla[10],
        caixa=tupla[11],
    )
    return {
        "id": tupla[0],
        "empresa_id": tupla[1],
        "data_referencia": _iso(tupla[2]),
        "receita": _num(tupla[3]),
        "lucro_liquido": _num(tupla[4]),
        "ebit": _num(tupla[5]),
        "ebitda": _num(tupla[6]),
        "ativo_total": _num(tupla[7]),
        "passivo_total": _num(tupla[8]),
        "patrimonio_liquido": _num(tupla[9]),
        "divida_bruta": _num(tupla[10]),
        "caixa": _num(tupla[11]),
        "indicadores_calculados": derivados,
    }


def serializar_dividendo(tupla):
    """Aceita tupla de 6 colunas (listar_dividendos) ou 7 colunas (listar_dividendos_por_ticker)."""
    if not tupla:
        return None
    if len(tupla) == 7:
        return {
            "id": tupla[0],
            "ativo_id": tupla[1],
            "ticker": tupla[2],
            "data_com": _iso(tupla[3]),
            "data_pagamento": _iso(tupla[4]),
            "tipo": tupla[5],
            "valor_por_acao": _num(tupla[6]),
        }
    return {
        "id": tupla[0],
        "ativo_id": tupla[1],
        "data_com": _iso(tupla[2]),
        "data_pagamento": _iso(tupla[3]),
        "tipo": tupla[4],
        "valor_por_acao": _num(tupla[5]),
    }


def serializar_indicador_macro(tupla):
    if not tupla:
        return None
    return {
        "id": tupla[0],
        "data": _iso(tupla[1]),
        "selic": _num(tupla[2]),
        "ipca": _num(tupla[3]),
        "dolar": _num(tupla[4]),
        "ibc_br": _num(tupla[5]),
        "credito_total": _num(tupla[6]),
        "inadimplencia": _num(tupla[7]),
    }


# ============================================================
# SERIALIZADORES DO DATA WAREHOUSE (SCHEMA DW - STAR SCHEMA)
# ============================================================

def serializar_fact_mercado(tupla):
    if not tupla:
        return None
    res = {
        "id": tupla[0],
        "data_id": tupla[1],
        "data": _iso(tupla[2]),
        "ano": tupla[3],
        "trimestre": tupla[4],
        "nome_trimestre": tupla[5],
        "ativo_id": tupla[6],
        "ticker": tupla[7],
        "tipo_ativo": tupla[8],
        "empresa_id": tupla[9],
        "empresa_nome": tupla[10],
        "setor": tupla[11],
        "subsetor": tupla[12],
        "segmento": tupla[13],
        "preco_abertura": _num(tupla[14]),
        "preco_maximo": _num(tupla[15]),
        "preco_minimo": _num(tupla[16]),
        "preco_fechamento": _num(tupla[17]),
        "volume_financeiro": _num(tupla[18]),
        "quantidade_negocios": tupla[19],
    }
    if len(tupla) >= 22:
        res["preco_medio"] = _num(tupla[20])
        res["quantidade_titulos_negociados"] = tupla[21]
    return res


def serializar_fact_fundamento(tupla):
    if not tupla:
        return None
    derivados = _calcular_indicadores_derivados(
        receita=tupla[9],
        lucro_liquido=tupla[10],
        ebit=tupla[11],
        patrimonio_liquido=tupla[15],
        divida_bruta=tupla[16],
        caixa=tupla[17],
    )
    return {
        "id": tupla[0],
        "data_id": tupla[1],
        "data_referencia": _iso(tupla[2]),
        "ano": tupla[3],
        "trimestre": tupla[4],
        "empresa_id": tupla[5],
        "empresa_nome": tupla[6],
        "cnpj": tupla[7],
        "setor": tupla[8],
        "receita_liquida": _num(tupla[9]),
        "lucro_liquido": _num(tupla[10]),
        "ebit": _num(tupla[11]),
        "ebitda": _num(tupla[12]),
        "ativo_total": _num(tupla[13]),
        "passivo_total": _num(tupla[14]),
        "patrimonio_liquido": _num(tupla[15]),
        "divida_bruta": _num(tupla[16]),
        "caixa_equivalentes": _num(tupla[17]),
        "indicadores_calculados": derivados,
    }


def serializar_fact_dividendo(tupla):
    if not tupla:
        return None
    return {
        "id": tupla[0],
        "ativo_id": tupla[1],
        "ticker": tupla[2],
        "empresa_id": tupla[3],
        "empresa_nome": tupla[4],
        "data_com_id": tupla[5],
        "data_com": _iso(tupla[6]),
        "data_pagamento_id": tupla[7],
        "data_pagamento": _iso(tupla[8]),
        "tipo_provento": tupla[9],
        "valor_por_acao": _num(tupla[10]),
    }


def serializar_fact_macro(tupla):
    if not tupla:
        return None
    return {
        "id": tupla[0],
        "data_id": tupla[1],
        "data": _iso(tupla[2]),
        "ano": tupla[3],
        "trimestre": tupla[4],
        "ano_mes": tupla[5],
        "selic_meta": _num(tupla[6]),
        "ipca_mensal": _num(tupla[7]),
        "taxa_cambio_dolar": _num(tupla[8]),
        "indice_ibc_br": _num(tupla[9]),
        "saldo_credito_total": _num(tupla[10]),
        "taxa_inadimplencia": _num(tupla[11]),
    }


def serializar_agregado_setorial_dw(tupla):
    if not tupla:
        return None
    return {
        "setor": tupla[0],
        "quantidade_ativos": int(tupla[1] or 0),
        "quantidade_empresas": int(tupla[2] or 0),
        "volume_financeiro_total": _num(tupla[3]),
        "quantidade_negocios_total": int(tupla[4] or 0),
        "preco_medio_fechamento": round(float(tupla[5]), 4) if tupla[5] is not None else None,
        "data_inicial": _iso(tupla[6]),
        "data_final": _iso(tupla[7]),
    }


def serializar_dim_setor(tupla):
    if not tupla:
        return None
    return {
        "setor_id": tupla[0],
        "setor": tupla[1],
        "subsetor": tupla[2],
        "segmento": tupla[3],
    }


def serializar_dim_empresa(tupla):
    if not tupla:
        return None
    return {
        "empresa_id": tupla[0],
        "cnpj": tupla[1],
        "nome_razao_social": tupla[2],
        "nome_pregao": tupla[3],
        "setor_id": tupla[4],
        "setor": tupla[5],
        "subsetor": tupla[6],
        "segmento": tupla[7],
        "data_criacao": _iso(tupla[8]),
    }


def serializar_dim_ativo(tupla):
    if not tupla:
        return None
    return {
        "ativo_id": tupla[0],
        "empresa_id": tupla[1],
        "nome_razao_social": tupla[2],
        "ticker": tupla[3],
        "codigo_isin": tupla[4],
        "tipo_ativo": tupla[5],
        "mercado": tupla[6],
        "esta_ativo": bool(tupla[7]) if tupla[7] is not None else True,
    }


def serializar_dim_data(tupla):
    if not tupla:
        return None
    return {
        "data_id": tupla[0],
        "data_completa": _iso(tupla[1]),
        "ano": tupla[2],
        "trimestre": tupla[3],
        "nome_trimestre": tupla[4],
        "mes": tupla[5],
        "nome_mes": tupla[6],
        "ano_mes": tupla[7],
        "dia": tupla[8],
        "dia_semana": tupla[9],
        "nome_dia_semana": tupla[10],
        "eh_dia_util": bool(tupla[11]),
        "eh_fim_semana": bool(tupla[12]),
    }
