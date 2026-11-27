from datetime import date, datetime
from decimal import Decimal
import io
import json
import unittest
from unittest.mock import patch

from api.rotas import processar_requisicao_api
from api.servidor import application


class TesteRestAPISharesIQ(unittest.TestCase):
    """Testa todas as rotas da API REST (camada operacional public e Data Warehouse dw)."""

    def test_indice_api_e_openapi(self):
        status, payload = processar_requisicao_api("GET", "/api")
        self.assertEqual(status, 200)
        self.assertEqual(payload["servico"], "SharesIQ REST API")
        self.assertIn("/api/dw/mercado", payload["rotas_disponiveis"])

        status_oa, spec = processar_requisicao_api("GET", "/api/openapi.json")
        self.assertEqual(status_oa, 200)
        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertIn("/api/ativos/{ticker}", spec["paths"])

    @patch("api.rotas.dw_repository.schema_dw_existe", return_value=True)
    @patch("api.rotas.indicador_macro_repository.obter_ultima_data_macro", return_value=date(2025, 11, 10))
    @patch("api.rotas.cotacao_repository.obter_ultima_data_cotacao", return_value=date(2025, 11, 10))
    def test_health_check_ok(self, _mock_cot, _mock_mac, _mock_dw):
        status, payload = processar_requisicao_api("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["banco_conectado"])
        self.assertTrue(payload["schema_dw"]["disponivel"])
        self.assertEqual(payload["schema_public"]["ultima_data_cotacao"], date(2025, 11, 10))

    @patch("api.rotas.empresa_repository.listar_empresas")
    def test_listar_e_filtrar_empresas(self, mock_listar):
        mock_listar.return_value = [
            (1, "WEG S.A.", "84.429.695/0001-11", "Bens Industriais", "Máquinas e Equipamentos", "Motores, Compressores e Outros"),
            (2, "Itaú Unibanco Holding S.A.", "60.872.504/0001-23", "Financeiro", "Intermediários Financeiros", "Bancos"),
        ]
        status, payload = processar_requisicao_api("GET", "/api/empresas?setor=Industrial")
        self.assertEqual(status, 200)
        self.assertEqual(payload["total"], 0)

        status2, payload2 = processar_requisicao_api("GET", "/api/empresas?setor=Bens")
        self.assertEqual(status2, 200)
        self.assertEqual(payload2["total"], 1)
        self.assertEqual(payload2["dados"][0]["nome"], "WEG S.A.")

    @patch("api.rotas.empresa_repository.buscar_empresa_por_id")
    @patch("api.rotas.empresa_repository.criar_empresa", return_value=10)
    def test_criar_empresa_post(self, _mock_criar, mock_buscar):
        mock_buscar.return_value = (
            10,
            "Petróleo Brasileiro S.A.",
            "33.000.167/0001-01",
            "Petróleo, Gás e Biocombustíveis",
            "Petróleo, Gás e Biocombustíveis",
            "Exploração, Refino e Distribuição",
        )
        status, payload = processar_requisicao_api(
            "POST",
            "/api/empresas",
            corpo_json={
                "nome": "Petróleo Brasileiro S.A.",
                "cnpj": "33.000.167/0001-01",
                "setor": "Petróleo, Gás e Biocombustíveis",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(payload["dados"]["id"], 10)
        self.assertEqual(payload["dados"]["cnpj"], "33.000.167/0001-01")

    @patch("api.rotas.dividendo_repository.listar_dividendos_por_ativo")
    @patch("api.rotas.fundamento_repository.listar_fundamentos_por_empresa")
    @patch("api.rotas.cotacao_repository.listar_cotacoes_filtradas")
    @patch("api.rotas.ativo_repository.buscar_ativo_por_ticker")
    def test_detalhe_consolidado_ativo_por_ticker(
        self,
        mock_buscar_ativo,
        mock_cotacoes,
        mock_fundamentos,
        mock_dividendos,
    ):
        mock_buscar_ativo.return_value = (
            1,
            1,
            "WEGE3",
            "BRWEGEACNOR0",
            "ACAO",
            "B3",
            True,
            "WEG S.A.",
            "84.429.695/0001-11",
            "Bens Industriais",
            "Máquinas e Equipamentos",
            "Motores",
        )
        mock_cotacoes.return_value = [
            (
                100,
                1,
                "WEGE3",
                date(2025, 11, 10),
                Decimal("53.2000"),
                Decimal("54.8000"),
                Decimal("53.0000"),
                Decimal("54.2000"),
                Decimal("412500000.00"),
                28450,
            )
        ]
        mock_fundamentos.return_value = [
            (
                5,
                1,
                date(2025, 9, 30),
                Decimal("38000000000.00"),
                Decimal("6000000000.00"),
                Decimal("8500000000.00"),
                Decimal("9400000000.00"),
                Decimal("34000000000.00"),
                Decimal("14000000000.00"),
                Decimal("20000000000.00"),
                Decimal("3000000000.00"),
                Decimal("6500000000.00"),
            )
        ]
        mock_dividendos.return_value = [
            (12, 1, date(2025, 8, 15), date(2025, 8, 28), "DIVIDENDO", Decimal("0.425000"))
        ]

        status, payload = processar_requisicao_api("GET", "/api/ativos/WEGE3")
        self.assertEqual(status, 200)
        dados = payload["dados"]
        self.assertEqual(dados["ticker"], "WEGE3")
        self.assertEqual(dados["empresa"]["nome"], "WEG S.A.")
        self.assertEqual(dados["ultima_cotacao"]["fechamento"], 54.2)
        self.assertEqual(dados["fundamentos"][0]["indicadores_calculados"]["roe_percentual"], 30.0)
        self.assertEqual(dados["fundamentos"][0]["indicadores_calculados"]["divida_liquida"], -3500000000.0)
        self.assertEqual(dados["dividendos"][0]["valor_por_acao"], 0.425)

    @patch("api.rotas.indicador_macro_repository.obter_ultimo_indicador_macro")
    def test_macro_atual(self, mock_macro):
        mock_macro.return_value = (
            99,
            date(2025, 11, 10),
            Decimal("11.2500"),
            Decimal("0.4400"),
            Decimal("5.742000"),
            Decimal("151.4000"),
            Decimal("6210000.00"),
            Decimal("3.2100"),
        )
        status, payload = processar_requisicao_api("GET", "/api/macro/atual")
        self.assertEqual(status, 200)
        self.assertEqual(payload["dados"]["selic"], 11.25)
        self.assertEqual(payload["dados"]["dolar"], 5.742)

    @patch("api.rotas.dw_repository.obter_resumo_dw")
    def test_dw_resumo(self, mock_resumo):
        mock_resumo.return_value = {
            "dw_disponivel": True,
            "total_empresas": 412,
            "total_ativos": 528,
            "total_setores": 42,
            "total_datas": 1260,
            "total_fatos_mercado": 185400,
            "total_fatos_fundamentos": 3296,
            "total_fatos_dividendos": 4120,
            "total_fatos_macro": 1260,
            "ultima_data_mercado": date(2025, 11, 10),
        }
        status, payload = processar_requisicao_api("GET", "/api/dw/resumo")
        self.assertEqual(status, 200)
        self.assertTrue(payload["dados"]["dw_disponivel"])
        self.assertEqual(payload["dados"]["total_fatos_mercado"], 185400)

    @patch("api.rotas.dw_repository.consultar_fact_mercado")
    def test_dw_mercado_star_schema(self, mock_fact_mercado):
        mock_fact_mercado.return_value = [
            (
                1001,
                20251110,
                date(2025, 11, 10),
                2025,
                4,
                "T4",
                1,
                "WEGE3",
                "ACAO",
                1,
                "WEG S.A.",
                "Bens Industriais",
                "Máquinas e Equipamentos",
                "Motores",
                Decimal("53.2000"),
                Decimal("54.8000"),
                Decimal("53.0000"),
                Decimal("54.2000"),
                Decimal("412500000.00"),
                28450,
            )
        ]
        status, payload = processar_requisicao_api(
            "GET",
            "/api/dw/mercado?ticker=WEGE3&ano=2025&trimestre=4&limite=10",
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["camada"], "dw.fact_mercado")
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["dados"][0]["ticker"], "WEGE3")
        self.assertEqual(payload["dados"][0]["preco_fechamento"], 54.2)

    @patch("api.rotas.dw_repository.consultar_agregado_setorial_dw")
    def test_dw_agregado_setorial(self, mock_setores):
        mock_setores.return_value = [
            (
                "Financeiro",
                48,
                32,
                Decimal("98540000000.00"),
                4120000,
                Decimal("32.4512"),
                date(2025, 1, 2),
                date(2025, 11, 10),
            )
        ]
        status, payload = processar_requisicao_api("GET", "/api/dw/setores?ano=2025")
        self.assertEqual(status, 200)
        self.assertEqual(payload["dados"][0]["setor"], "Financeiro")
        self.assertEqual(payload["dados"][0]["quantidade_ativos"], 48)
        self.assertEqual(payload["dados"][0]["preco_medio_fechamento"], 32.4512)

    @patch("api.rotas.dw_repository.obter_resumo_dw")
    @patch("api.rotas.dw_repository.sincronizar_dw_incremental", return_value=420)
    def test_dw_sincronizar_post(self, _mock_sync, mock_resumo):
        mock_resumo.return_value = {"dw_disponivel": True, "total_fatos_mercado": 420}
        status, payload = processar_requisicao_api(
            "POST",
            "/api/dw/sincronizar",
            corpo_json={"data_minima": "2025-01-01"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["fatos_mercado_sincronizados"], 420)

    @patch("api.rotas.dw_repository.listar_dim_empresas")
    def test_wsgi_application_json_serializacao(self, mock_dim_emp):
        mock_dim_emp.return_value = [
            (
                1,
                "84.429.695/0001-11",
                "WEG S.A.",
                "WEG",
                1,
                "Bens Industriais",
                "Máquinas e Equipamentos",
                "Motores",
                datetime(2025, 1, 15, 10, 30, 0),
            )
        ]
        status_capturado = {}

        def start_response(status, headers):
            status_capturado["status"] = status
            status_capturado["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/api/dw/dimensoes/empresas",
            "QUERY_STRING": "",
            "wsgi.input": io.BytesIO(b""),
        }
        resposta_bytes = b"".join(application(environ, start_response))
        corpo = json.loads(resposta_bytes.decode("utf-8"))

        self.assertEqual(status_capturado["status"], "200 OK")
        self.assertEqual(corpo["dimensao"], "dw.dim_empresa")
        self.assertEqual(corpo["dados"][0]["nome_razao_social"], "WEG S.A.")
        self.assertEqual(corpo["dados"][0]["data_criacao"], "2025-01-15T10:30:00")

    def test_erros_validacao_e_404(self):
        status_400, payload_400 = processar_requisicao_api("GET", "/api/cotacoes?limite=abc")
        self.assertEqual(status_400, 400)
        self.assertIn("limite", payload_400["erro"])

        status_404, payload_404 = processar_requisicao_api("GET", "/api/rota_inexistente")
        self.assertEqual(status_404, 404)
        self.assertEqual(payload_404["status"], 404)

    def test_divisao_janelas_bcb_sgs(self):
        from etl.coletar_bcb import _dividir_intervalo_datas

        janelas = _dividir_intervalo_datas(date(2015, 1, 1), date(2025, 12, 31), max_dias=1800)
        self.assertEqual(len(janelas), 3)
        self.assertEqual(janelas[0][0], date(2015, 1, 1))
        self.assertEqual(janelas[-1][1], date(2025, 12, 31))

    @patch("etl.coletar_bcb.integralizar_base_bcb")
    def test_rota_sincronizar_bcb(self, mock_integr):
        mock_integr.return_value = {
            "datas_processadas_lote": 1250,
            "observacoes_coletadas_api": {"selic": 1250, "dolar": 1250, "ipca": 60},
        }
        status, payload = processar_requisicao_api(
            "POST",
            "/api/macro/sincronizar-bcb",
            corpo_json={"anos_historico": 5},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["dados"]["datas_processadas_lote"], 1250)

    def test_parser_cvm_dfp_zip_em_memoria(self):
        import tempfile
        from pathlib import Path
        import zipfile
        from etl.parser_cvm import ler_arquivo_dfp_zip

        cabecalho = "CNPJ_CIA;DT_REFER;DENOM_CIA;CD_CVM;ESCALA_MOEDA;ORDEM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA\n"
        dre_csv = (
            cabecalho
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;PENÚLTIMO;3.01;Receita;30000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;3.01;Receita;38000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;3.05;EBIT;8500000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;3.11;Lucro Líquido;6000000\n"
        )
        bpa_csv = (
            cabecalho
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;1;Ativo Total;34000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;1.01.01;Caixa;4000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;1.01.02;Aplicações;2500000\n"
        )
        bpp_csv = (
            cabecalho
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;2.01;Passivo Circ;10000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;2.02;Passivo Não Circ;4000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;2.03;Patrimônio Líquido;20000000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;2.01.04;Empréstimos CP;1200000\n"
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;2.02.01;Empréstimos LP;1800000\n"
        )
        dfc_csv = (
            cabecalho
            + "84.429.695/0001-11;2024-12-31;WEG S.A.;005410;MIL;ÚLTIMO;6.01.01.02;Depreciação e Amortização;900000\n"
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            zip_path = Path(tmpdir) / "dfp_cia_aberta_2024.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("dfp_cia_aberta_DRE_con_2024.csv", dre_csv.encode("latin-1"))
                zf.writestr("dfp_cia_aberta_BPA_con_2024.csv", bpa_csv.encode("latin-1"))
                zf.writestr("dfp_cia_aberta_BPP_con_2024.csv", bpp_csv.encode("latin-1"))
                zf.writestr("dfp_cia_aberta_DFC_MI_con_2024.csv", dfc_csv.encode("latin-1"))

            registros = list(ler_arquivo_dfp_zip(zip_path))
            self.assertEqual(len(registros), 1)
            reg = registros[0]
            self.assertEqual(reg.cnpj, "84.429.695/0001-11")
            self.assertEqual(reg.receita, Decimal("38000000000.00"))
            self.assertEqual(reg.ebit, Decimal("8500000000.00"))
            self.assertEqual(reg.ebitda, Decimal("9400000000.00"))
            self.assertEqual(reg.lucro_liquido, Decimal("6000000000.00"))
            self.assertEqual(reg.ativo_total, Decimal("34000000000.00"))
            self.assertEqual(reg.passivo_total, Decimal("14000000000.00"))
            self.assertEqual(reg.patrimonio_liquido, Decimal("20000000000.00"))
            self.assertEqual(reg.divida_bruta, Decimal("3000000000.00"))
            self.assertEqual(reg.caixa, Decimal("6500000000.00"))

    def test_filtro_eh_acao_brasileira(self):
        from etl.conciliador_b3_cvm import eh_acao_brasileira

        self.assertTrue(eh_acao_brasileira("WEGE3", "ON  EJ  NM", "BRWEGEACNOR0"))
        self.assertTrue(eh_acao_brasileira("PETR4", "PN  EDJ N2", "BRPETRACNPR6"))
        self.assertTrue(eh_acao_brasileira("BPAC11", "UNT EX  N2", "BRBPACUNT006"))
        self.assertFalse(eh_acao_brasileira("AAPL34", "DRN", "BRAAPLBDR004"))
        self.assertFalse(eh_acao_brasileira("A1AP34", "DRN", "BRA1APBDR001"))
        self.assertFalse(eh_acao_brasileira("BOVA11", "CI", "BRBOVACTF003"))


if __name__ == "__main__":
    unittest.main()
