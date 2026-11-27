"""
etl/conciliador_b3_cvm.py

Conciliador de Entidades (Entity Resolution) entre B3 (COTAHIST) e CVM (Cadastro/DFP)
e Carregador em Massa (Bulk Loader via PostgreSQL COPY) das cotações históricas para
public.ativos, public.cotacoes e dw.fact_mercado.

Como funciona a conciliação B3 <-> CVM:
  1. Dicionário Canônico de Radicais de Ticker B3 -> CNPJ CVM (cobrindo emissores
     cujo nome de pregão na B3 difere da razão social na CVM, ex.: BBAS -> Banco do Brasil,
     ASAI -> Sendas Distribuidora, CSNA -> Siderúrgica Nacional, PRIO -> Prio S.A.).
  2. Casamento exato e por prefixo de 12 caracteres (limite posicional do NOMRES da B3)
     contra o DENOM_COMERC (Nome de Pregão) e a DENOM_SOCIAL do cad_cia_aberta.csv da CVM.
  3. Casamento por tokens significativos normalizados (priorizando companhias com
     SIT == 'ATIVO' e demonstrações publicadas em public.fundamentos).
  4. Geração do relatório auditável data/processed/conciliacao_b3_cvm.csv.

Uso (a partir da raiz do projeto):
    python -m etl.conciliador_b3_cvm
    python -m etl.conciliador_b3_cvm --anos-recentes 5
"""

from __future__ import annotations

import argparse
import csv
import datetime
from decimal import Decimal
import json
from pathlib import Path
import re
import unicodedata

from database.conexao import conectar
from repositories.ativo_repository import (
    inserir_ativos_em_lote,
    obter_mapa_ativos_por_ticker,
)
from repositories.cotacao_repository import inserir_cotacoes_em_lote
from repositories.dw_repository import (
    garantir_schema_dw,
    obter_resumo_dw,
    sincronizar_dw_incremental,
)
from repositories.empresa_repository import (
    listar_empresas,
    obter_ou_criar_empresa_por_nome,
)
from repositories.fundamento_repository import listar_fundamentos

TAMANHO_LOTE_COPY = 100_000

STOPWORDS_CORPORATIVAS = {
    "SA",
    "S",
    "A",
    "CIA",
    "COMPANHIA",
    "HOLDING",
    "PARTICIPACOES",
    "PART",
    "EM",
    "RECUPERACAO",
    "JUDICIAL",
    "LIQUIDACAO",
    "EXTRAJUDICIAL",
    "BCO",
    "BANCO",
    "DE",
    "DO",
    "DA",
    "DOS",
    "DAS",
    "E",
    "BRASIL",
    "BRASILEIRA",
    "BRASILEIRO",
    "ON",
    "PN",
    "UNT",
    "LTDA",
}

# Mapa canônico de radicais de 4 letras (B3) -> CNPJ oficial na CVM
# responsavel por igualar as empresas na B3 e CVM pra nao permitir duplicidades
# futuramente usar o FCA na CVM pra uma fonte automatica e ja integrada
MAPA_RADICAL_TICKER_CNPJ: dict[str, str] = {
    "PETR": "33.000.167/0001-01",
    "VALE": "33.592.510/0001-54",
    "WEGE": "84.429.695/0001-11",
    "ITUB": "60.872.504/0001-23",
    "ITSA": "61.532.644/0001-15",
    "BBDC": "60.746.948/0001-12",
    "BBAS": "00.000.000/0001-91",
    "SANB": "90.400.888/0001-42",
    "BPAC": "30.306.294/0001-45",
    "B3SA": "09.346.601/0001-25",
    "ABEV": "07.526.557/0001-00",
    "RENT": "16.670.085/0001-55",
    "SUZB": "16.404.287/0001-55",
    "KLBN": "89.637.490/0001-45",
    "RADL": "61.585.865/0001-51",
    "EQTL": "03.220.438/0001-73",
    "EQMA": "06.272.793/0001-84",
    "EQPA": "04.895.728/0001-80",
    "PRIO": "10.629.105/0001-68",
    "BRAV": "12.091.809/0001-55",
    "RRRP": "12.091.809/0001-55",
    "RECV": "33.931.491/0001-70",
    "LREN": "92.754.738/0001-62",
    "MGLU": "47.960.950/0001-21",
    "JBSS": "02.916.265/0001-60",
    "BRFS": "01.838.723/0001-27",
    "MRFG": "03.853.896/0001-40",
    "BEEF": "67.620.377/0001-14",
    "GGBR": "33.611.500/0001-19",
    "GOAU": "33.611.500/0001-19",
    "CSNA": "33.042.730/0001-04",
    "USIM": "60.894.730/0001-05",
    "CBAV": "61.409.892/0001-73",
    "EMBR": "07.689.002/0001-89",
    "ELET": "00.001.180/0001-26",
    "SBSP": "43.776.517/0001-80",
    "CSMG": "17.281.106/0001-03",
    "SAPR": "76.484.013/0001-45",
    "CMIG": "17.155.730/0001-64",
    "CPLE": "76.483.817/0001-20",
    "CPFE": "02.429.144/0001-93",
    "ENGI": "00.864.214/0001-06",
    "EGIE": "02.474.103/0001-19",
    "NEOE": "01.083.200/0001-18",
    "TAEE": "07.859.971/0001-30",
    "TRPL": "02.998.611/0001-04",
    "ISAE": "02.998.611/0001-04",
    "AURE": "28.594.234/0001-23",
    "ENEV": "04.423.567/0001-21",
    "ALUP": "08.364.948/0001-38",
    "VIVT": "02.558.157/0001-62",
    "TIMS": "02.421.421/0001-11",
    "TOTS": "53.113.791/0001-22",
    "LWSA": "02.351.877/0001-52",
    "INTB": "82.901.000/0001-27",
    "POSI": "81.243.735/0001-48",
    "HAPV": "63.554.067/0001-98",
    "RDOR": "06.047.087/0001-39",
    "FLRY": "60.840.055/0001-31",
    "HYPE": "02.932.074/0001-91",
    "DASA": "61.486.650/0001-83",
    "MATD": "16.676.520/0001-59",
    "ODPV": "58.119.199/0001-51",
    "RAIL": "02.387.241/0001-60",
    "CCRO": "02.846.056/0001-97",
    "ECOR": "04.149.454/0001-80",
    "UGPA": "33.256.439/0001-39",
    "CSAN": "50.746.577/0001-15",
    "VBBR": "34.274.233/0001-02",
    "RAIZ": "33.453.598/0001-23",
    "SLCE": "89.096.457/0001-55",
    "SMTO": "51.466.860/0001-56",
    "TTEN": "94.813.102/0001-70",
    "CAML": "64.904.295/0001-03",
    "ASAI": "06.057.223/0001-71",
    "CRFB": "45.543.915/0001-81",
    "PCAR": "47.508.411/0001-56",
    "MULT": "07.816.890/0001-53",
    "IGTI": "40.633.285/0001-08",
    "ALOS": "05.878.397/0001-32",
    "CYRE": "73.178.600/0001-18",
    "MRVE": "08.343.492/0001-20",
    "EZTC": "08.312.229/0001-73",
    "DIRR": "16.614.075/0001-00",
    "CURY": "08.797.760/0001-83",
    "TEND": "71.476.527/0001-35",
    "NTCO": "71.673.990/0001-77",
    "BBSE": "17.344.597/0001-94",
    "CXSE": "34.020.354/0001-10",
    "PSSA": "02.149.205/0001-69",
    "IRBR": "33.376.989/0001-91",
    "COGN": "02.800.026/0001-40",
    "YDUQ": "08.807.432/0001-10",
    "AZZA": "16.590.234/0001-76",
    "ARZZ": "16.590.234/0001-76",
    "CEAB": "45.242.914/0001-05",
    "CVCB": "10.760.260/0001-19",
    "POMO": "88.611.835/0001-29",
    "MYPK": "61.156.113/0001-75",
    "GOLL": "06.164.253/0001-87",
    "AZUL": "09.305.994/0001-29",
    "ALPK": "60.537.263/0001-66",
    "LOGG": "09.041.168/0001-10",
    "LJQQ": "96.418.264/0218-02",
    "MEAL": "17.314.329/0001-20",
    "MLAS": "59.717.553/0001-02",
}


def eh_acao_brasileira(
    ticker: str | None,
    especificacao: str | None = None,
    codigo_isin: str | None = None,
) -> bool:
    """Retorna True apenas para ações ordinárias, preferenciais e units brasileiras
    (excluindo BDRs estrangeiros terminados em 32/33/34/35/39, ETFs e FIIs)."""
    t = (ticker or "").strip().upper()
    e = (especificacao or "").strip().upper()
    i = (codigo_isin or "").strip().upper()

    if not t:
        return False
    if "BDR" in i or re.search(r"\bDR[123N]?\b", e) or e.startswith("DR"):
        return False
    if re.search(r"(32|33|34|35|39)$", t):
        return False
    if not re.match(r"^[A-Z]{4}(3|4|5|6|7|8|11)$", t):
        return False
    if e.startswith("CI"):
        return False
    return True


def limpar_ativos_e_cotacoes_b3() -> None:
    """Remove cotações, ativos e empresas órfãs sem CNPJ (como BDRs estrangeiros),
    preservando integralmente as empresas da CVM, public.fundamentos e public.indicadores_macro."""
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'dw' AND table_name = 'fact_mercado'
                )
            """)
            if cursor.fetchone()[0]:
                cursor.execute("TRUNCATE TABLE dw.fact_mercado RESTART IDENTITY")
                cursor.execute("DELETE FROM dw.dim_ativo")
                cursor.execute("""
                    DELETE FROM dw.dim_empresa de
                    WHERE de.cnpj IS NULL
                      AND NOT EXISTS (
                          SELECT 1 FROM dw.fact_fundamentos ff WHERE ff.empresa_id = de.empresa_id
                      )
                """)

            cursor.execute("TRUNCATE TABLE public.cotacoes RESTART IDENTITY")
            cursor.execute("DELETE FROM public.ativos")
            cursor.execute("ALTER SEQUENCE public.ativos_id_seq RESTART WITH 1")
            cursor.execute("""
                DELETE FROM public.empresas e
                WHERE e.cnpj IS NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM public.fundamentos f WHERE f.empresa_id = e.id
                  )
            """)
        conexao.commit()
        print("[B3 -> LIMPEZA] BDRs estrangeiros e cotações antigas removidos (CVM e BCB preservados).")
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def _tokens_limpos(texto: str | None) -> list[str]:
    if not texto:
        return []
    sem_acento = (
        unicodedata.normalize("NFKD", texto)
        .encode("ascii", "ignore")
        .decode("ascii")
        .upper()
    )
    alfanum = re.sub(r"[^A-Z0-9 ]", " ", sem_acento)
    return [t for t in alfanum.split() if t not in STOPWORDS_CORPORATIVAS]


class ConciliadorB3CVM:
    """Resolve nomes resumidos e tickers da B3 para o empresa_id correspondente na CVM."""

    def __init__(self, caminho_empresas_cvm_csv: Path = Path("./data/processed/empresas_cvm.csv")):
        self.cnpj_para_id: dict[str, int] = {}
        self.id_para_empresa: dict[int, tuple[str, str | None]] = {}
        self.nome_exato_para_id: dict[str, int] = {}

        empresas_Com_fundamentos = {f[1] for f in listar_fundamentos()}

        for emp_id, nome, cnpj, *_ in listar_empresas():
            self.id_para_empresa[emp_id] = (nome, cnpj)
            self.nome_exato_para_id[nome.strip().upper()] = emp_id
            if cnpj:
                self.cnpj_para_id[cnpj.strip()] = emp_id

        self.idx_compacto: dict[str, int] = {}
        self.idx_tok1: dict[str, int] = {}
        self.idx_tok2: dict[str, int] = {}
        self.lista_prefixos: list[tuple[str, int]] = []

        candidatos_cvm: list[tuple[int, bool, bool, str, str]] = []
        if caminho_empresas_cvm_csv.exists():
            with open(caminho_empresas_cvm_csv, mode="r", encoding="utf-8-sig", newline="") as f:
                for linha in csv.DictReader(f, delimiter=";"):
                    cnpj = (linha.get("cnpj") or "").strip()
                    emp_id = self.cnpj_para_id.get(cnpj)
                    if emp_id is None:
                        continue
                    eh_ativo = (linha.get("situacao") or "").strip().upper() == "ATIVO"
                    tem_fund = emp_id in empresas_Com_fundamentos
                    candidatos_cvm.append((
                        emp_id,
                        tem_fund,
                        eh_ativo,
                        linha.get("nome_pregao") or "",
                        linha.get("nome_razao_social") or "",
                    ))
        else:
            for emp_id, (nome, cnpj) in self.id_para_empresa.items():
                if cnpj:
                    candidatos_cvm.append((
                        emp_id,
                        emp_id in empresas_Com_fundamentos,
                        True,
                        nome,
                        nome,
                    ))

        # Ordena para que empresas ativas e com fundamentos tenham prioridade máxima (sobrescrevam)
        candidatos_cvm.sort(key=lambda item: (item[1], item[2]))

        for emp_id, _tem_fund, _eh_ativo, pregao, razao in candidatos_cvm:
            for texto in (razao, pregao):
                toks = _tokens_limpos(texto)
                if not toks:
                    continue
                unido = "".join(toks)
                self.idx_compacto[unido] = emp_id
                self.idx_compacto[unido[:12]] = emp_id
                if len(toks[0]) >= 3:
                    self.idx_tok1[toks[0]] = emp_id
                if len(toks) >= 2:
                    self.idx_tok2[toks[0] + toks[1]] = emp_id
                self.lista_prefixos.append((unido, emp_id))

    def resolver_empresa_id(
        self,
        ticker: str,
        nome_resumido_b3: str,
        criar_se_nao_encontrar: bool = True,
    ) -> tuple[int | None, str]:
        """Retorna (empresa_id, metodo_conciliacao)."""
        ticker_limpo = ticker.strip().upper()
        radical = ticker_limpo[:4]
        nome_b3 = (nome_resumido_b3 or radical).strip().upper()

        # 1. Mapa canônico por radical de ticker B3 -> CNPJ CVM
        cnpj_canonico = MAPA_RADICAL_TICKER_CNPJ.get(radical)
        if cnpj_canonico and cnpj_canonico in self.cnpj_para_id:
            return self.cnpj_para_id[cnpj_canonico], "RADICAL_CANONICO_CVM"

        # 2. Nome exato já existente no banco
        if nome_b3 in self.nome_exato_para_id:
            return self.nome_exato_para_id[nome_b3], "NOME_EXATO_DB"

        # 3. Casamento normalizado por tokens / 12 caracteres (DENOM_COMERC / DENOM_SOCIAL)
        toks = _tokens_limpos(nome_b3)
        unido = "".join(toks)
        if unido:
            emp_id = self.idx_compacto.get(unido) or self.idx_compacto.get(unido[:12])
            if emp_id is not None:
                return emp_id, "PREGAO_COMPACTO_CVM"

            if len(toks) >= 2 and (toks[0] + toks[1]) in self.idx_tok2:
                return self.idx_tok2[toks[0] + toks[1]], "DOIS_TOKENS_CVM"

            if len(toks[0]) >= 3 and toks[0] in self.idx_tok1:
                return self.idx_tok1[toks[0]], "PRIMEIRO_TOKEN_CVM"

            if len(unido) >= 4:
                for cand_unido, cand_id in reversed(self.lista_prefixos):
                    if cand_unido.startswith(unido) or unido.startswith(cand_unido):
                        return cand_id, "PREFIXO_CVM"

        if not criar_se_nao_encontrar:
            return None, "NAO_CONCILIADO"

        # 4. Cria nova empresa operacional para emissores exclusivos da B3
        novo_id = obter_ou_criar_empresa_por_nome(
            nome=nome_b3,
            setor="Mercado de Capitais B3",
        )
        self.nome_exato_para_id[nome_b3] = novo_id
        self.id_para_empresa[novo_id] = (nome_b3, None)
        return novo_id, "CRIADA_EMISSOR_B3"


def carregar_cotacoes_b3_conciliadas(
    pasta_processed: Path = Path("./data/processed"),
    anos_recentes: int | None = None,
    incluir_fiis: bool = False,
    limpar_antes: bool = False,
    sincronizar_dw: bool = True,
) -> dict[str, object]:
    """Lê os arquivos cotacoes_COTAHIST_A*.csv em data/processed/, filtra apenas ações
    brasileiras (removendo BDRs estrangeiros), concilia cada ativo com a empresa
    correspondente da CVM em public.empresas, cadastra public.ativos em lote,
    carrega public.cotacoes via PostgreSQL COPY e sincroniza o Data Warehouse."""
    arquivos_csv = sorted(pasta_processed.glob("cotacoes_COTAHIST_A*.csv"))
    if not arquivos_csv:
        raise FileNotFoundError(f"Nenhum arquivo cotacoes_COTAHIST_A*.csv encontrado em {pasta_processed}")

    if anos_recentes is not None and anos_recentes > 0:
        arquivos_csv = arquivos_csv[-anos_recentes:]

    if limpar_antes:
        limpar_ativos_e_cotacoes_b3()

    codigos_bdi_aceitos = {"02", "12"} if incluir_fiis else {"02"}

    print(
        f"[B3 <-> CVM] Inicializando Conciliador de Entidades para {len(arquivos_csv)} arquivo(s) anual(is)..."
    )
    conciliador = ConciliadorB3CVM(pasta_processed / "empresas_cvm.csv")

    # Passo 1: Descobrir todos os tickers únicos (apenas ações brasileiras) e conciliá-los
    catalogo_tickers: dict[str, tuple[str, str, str]] = {}
    for caminho_csv in arquivos_csv:
        with open(caminho_csv, mode="r", encoding="utf-8-sig", newline="") as f:
            for linha in csv.DictReader(f, delimiter=";"):
                if linha.get("tipo_mercado") != "010":
                    continue
                bdi = linha.get("codigo_bdi") or ""
                if bdi not in codigos_bdi_aceitos:
                    continue
                ticker = (linha.get("ticker") or "").strip().upper()
                espec = (linha.get("especificacao") or "").strip()
                isin = (linha.get("codigo_isin") or "").strip()
                if bdi == "02" and not eh_acao_brasileira(ticker, espec, isin):
                    continue
                if not ticker:
                    continue
                catalogo_tickers[ticker] = (
                    (linha.get("nome_resumido_empresa") or "").strip(),
                    isin,
                    "FII" if bdi == "12" else "ACAO",
                )

    tuplas_ativos: list[tuple] = []
    relatorio_conciliacao: list[list[object]] = []
    contagem_metodos: dict[str, int] = {}

    for ticker in sorted(catalogo_tickers.keys()):
        nome_b3, isin, tipo_ativo = catalogo_tickers[ticker]
        emp_id, metodo = conciliador.resolver_empresa_id(
            ticker=ticker,
            nome_resumido_b3=nome_b3,
            criar_se_nao_encontrar=True,
        )
        contagem_metodos[metodo] = contagem_metodos.get(metodo, 0) + 1
        nome_cvm, cnpj_cvm = conciliador.id_para_empresa.get(emp_id, (nome_b3, None))
        relatorio_conciliacao.append([
            ticker,
            nome_b3,
            emp_id,
            cnpj_cvm or "",
            nome_cvm,
            metodo,
        ])
        tuplas_ativos.append((
            emp_id,
            ticker,
            isin or None,
            tipo_ativo,
            "B3",
        ))

    # Salva relatório de conciliação em data/processed/conciliacao_b3_cvm.csv
    caminho_relatorio = pasta_processed / "conciliacao_b3_cvm.csv"
    with open(caminho_relatorio, mode="w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";", lineterminator="\r\n")
        escritor.writerow(["ticker", "nome_b3", "empresa_id", "cnpj_cvm", "nome_empresa_vinculada", "metodo_conciliacao"])
        escritor.writerows(relatorio_conciliacao)

    inserir_ativos_em_lote(tuplas_ativos)
    mapa_ativos = obter_mapa_ativos_por_ticker()
    print(
        f"[B3 <-> CVM] {len(tuplas_ativos)} ativos vinculados em public.ativos. "
        f"Métodos: {contagem_metodos}"
    )

    # Passo 2: Carregar cotações em massa via COPY
    total_cotacoes = 0
    lote: list[tuple] = []
    menor_data_carregada: str | None = None

    for caminho_csv in arquivos_csv:
        linhas_arquivo = 0
        with open(caminho_csv, mode="r", encoding="utf-8-sig", newline="") as f:
            for linha in csv.DictReader(f, delimiter=";"):
                if linha.get("tipo_mercado") != "010":
                    continue
                if (linha.get("codigo_bdi") or "") not in codigos_bdi_aceitos:
                    continue

                ticker = (linha.get("ticker") or "").strip().upper()
                ativo_id = mapa_ativos.get(ticker)
                if ativo_id is None:
                    continue

                fator_int = int(linha.get("fator_cotacao") or 1)
                fator = Decimal(fator_int if fator_int > 0 else 1)
                fechamento_ajustado = (Decimal(linha["fechamento"]) / fator).quantize(Decimal("0.0001"))
                if fechamento_ajustado <= 0:
                    continue

                dt_pregao = linha["data_pregao"]
                if menor_data_carregada is None or dt_pregao < menor_data_carregada:
                    menor_data_carregada = dt_pregao

                lote.append((
                    ativo_id,
                    dt_pregao,
                    (Decimal(linha["abertura"]) / fator).quantize(Decimal("0.0001")),
                    (Decimal(linha["maxima"]) / fator).quantize(Decimal("0.0001")),
                    (Decimal(linha["minima"]) / fator).quantize(Decimal("0.0001")),
                    fechamento_ajustado,
                    Decimal(linha["volume_negociado"]).quantize(Decimal("0.01")),
                    int(linha.get("numero_negocios") or 0),
                    (Decimal(linha["medio"]) / fator).quantize(Decimal("0.0001")),
                    int(linha.get("quantidade_negociada") or 0),
                ))
                linhas_arquivo += 1

                if len(lote) >= TAMANHO_LOTE_COPY:
                    total_cotacoes += inserir_cotacoes_em_lote(lote)
                    lote.clear()

        if lote:
            total_cotacoes += inserir_cotacoes_em_lote(lote)
            lote.clear()

        print(f"[B3 -> PUBLIC] {caminho_csv.name}: {linhas_arquivo:,} cotações carregadas.")

    resumo_dw = None
    if sincronizar_dw:
        print("[B3 -> DW] Sincronizando modelo estrela (dw.dim_ativo, dw.dim_data, dw.fact_mercado)...")
        garantir_schema_dw()
        filtro_dw = menor_data_carregada if (anos_recentes and not limpar_antes) else None
        sincronizar_dw_incremental(data_minima=filtro_dw)
        resumo_dw = obter_resumo_dw()
        print(
            f"[B3 -> DW] Concluído: {resumo_dw['total_fatos_mercado']:,} fatos em dw.fact_mercado."
        )

    conciliados_cvm = sum(
        v for k, v in contagem_metodos.items() if k != "CRIADA_EMISSOR_B3"
    )
    return {
        "total_ativos_processados": len(tuplas_ativos),
        "ativos_conciliados_com_cvm": conciliados_cvm,
        "taxa_conciliacao_cvm_pct": round((conciliados_cvm / len(tuplas_ativos)) * 100, 2)
        if tuplas_ativos
        else 0.0,
        "metodos_conciliacao": contagem_metodos,
        "relatorio_salvo_em": str(caminho_relatorio),
        "total_cotacoes_carregadas": total_cotacoes,
        "schema_dw": resumo_dw,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Concilia os ativos da B3 com as empresas da CVM e carrega as cotações no PostgreSQL (public + dw)"
    )
    parser.add_argument(
        "--pasta-processed",
        type=str,
        default="./data/processed",
        help="pasta contendo cotacoes_COTAHIST_A*.csv e empresas_cvm.csv (padrão: ./data/processed)",
    )
    parser.add_argument(
        "--anos-recentes",
        type=int,
        default=None,
        help="opcional: carregar apenas os N arquivos anuais mais recentes (padrão: todos os 11 anos)",
    )
    parser.add_argument(
        "--incluir-fiis",
        action="store_true",
        help="inclui também Fundos Imobiliários (BDI 12) além de ações lote padrão (BDI 02)",
    )
    parser.add_argument(
        "--limpar-antes",
        action="store_true",
        help="limpa cotações, ativos e emissores B3 órfãos (como BDRs) antes de recarregar (preserva CVM e BCB)",
    )
    args = parser.parse_args()

    resultado = carregar_cotacoes_b3_conciliadas(
        pasta_processed=Path(args.pasta_processed),
        anos_recentes=args.anos_recentes,
        incluir_fiis=args.incluir_fiis,
        limpar_antes=args.limpar_antes,
        sincronizar_dw=True,
    )
    print("\n=== Resumo da Conciliação B3 <-> CVM e Carga SQL ===")
    print(json.dumps(resultado, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
