import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlparse

from api.rotas import processar_requisicao_api
from api.serializadores import CodificadorJSONSharesIQ


DIRETORIO_RAIZ = Path(__file__).resolve().parent.parent
DIRETORIO_FRONTEND = DIRETORIO_RAIZ / "frontend"


class ManipuladorHTTPSharesIQ(SimpleHTTPRequestHandler):
    """Manipulador HTTP que atende a API REST em /api/* e serve o frontend estático em /."""

    def __init__(self, *args, **kwargs):
        diretorio_base = str(DIRETORIO_FRONTEND if DIRETORIO_FRONTEND.exists() else DIRETORIO_RAIZ)
        super().__init__(*args, directory=diretorio_base, **kwargs)

    def _adicionar_cabecalhos_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def _enviar_json(self, status_code, payload):
        corpo_bytes = json.dumps(
            payload,
            cls=CodificadorJSONSharesIQ,
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")

        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo_bytes)))
        self._adicionar_cabecalhos_cors()
        self.end_headers()
        self.wfile.write(corpo_bytes)

    def _eh_rota_api(self):
        caminho = urlparse(self.path).path
        return caminho == "/api" or caminho.startswith("/api/")

    def _ler_corpo_json(self):
        tamanho = int(self.headers.get("Content-Length", "0") or 0)
        if tamanho <= 0:
            return {}
        bruto = self.rfile.read(tamanho).decode("utf-8")
        if not bruto.strip():
            return {}
        return json.loads(bruto)

    def do_OPTIONS(self):
        self.send_response(204)
        self._adicionar_cabecalhos_cors()
        self.end_headers()

    def do_GET(self):
        if self._eh_rota_api():
            status_code, payload = processar_requisicao_api("GET", self.path)
            self._enviar_json(status_code, payload)
            return

        super().do_GET()

    def do_POST(self):
        if not self._eh_rota_api():
            self._enviar_json(404, {"erro": "Rota POST disponível apenas em /api/*.", "status": 404})
            return

        try:
            corpo_json = self._ler_corpo_json()
        except json.JSONDecodeError as exc:
            self._enviar_json(
                400,
                {
                    "erro": "JSON malformado no corpo da requisição.",
                    "detalhe": str(exc),
                    "status": 400,
                },
            )
            return

        status_code, payload = processar_requisicao_api("POST", self.path, corpo_json=corpo_json)
        self._enviar_json(status_code, payload)


def application(environ, start_response):
    """Interface WSGI padrão para execução em servidores de produção (Gunicorn, Waitress, etc.)."""
    metodo = environ.get("REQUEST_METHOD", "GET").upper()
    caminho = environ.get("PATH_INFO", "/")
    query = environ.get("QUERY_STRING", "")
    url_completa = f"{caminho}?{query}" if query else caminho

    cabecalhos_padrao = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
    ]

    if metodo == "OPTIONS":
        start_response("204 No Content", cabecalhos_padrao)
        return [b""]

    corpo_json = None
    if metodo == "POST":
        try:
            tamanho = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            tamanho = 0
        if tamanho > 0:
            bruto = environ["wsgi.input"].read(tamanho).decode("utf-8")
            if bruto.strip():
                try:
                    corpo_json = json.loads(bruto)
                except json.JSONDecodeError as exc:
                    corpo_erro = json.dumps(
                        {"erro": "JSON inválido.", "detalhe": str(exc), "status": 400},
                        ensure_ascii=False,
                    ).encode("utf-8")
                    start_response("400 Bad Request", cabecalhos_padrao)
                    return [corpo_erro]

    status_code, payload = processar_requisicao_api(metodo, url_completa, corpo_json=corpo_json)
    corpo_bytes = json.dumps(
        payload,
        cls=CodificadorJSONSharesIQ,
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    mapa_status = {
        200: "200 OK",
        201: "201 Created",
        400: "400 Bad Request",
        404: "404 Not Found",
        405: "405 Method Not Allowed",
        503: "503 Service Unavailable",
    }
    status_http = mapa_status.get(status_code, f"{status_code} OK")
    start_response(status_http, cabecalhos_padrao + [("Content-Length", str(len(corpo_bytes)))])
    return [corpo_bytes]


def criar_servidor(host="127.0.0.1", porta=8000):
    """Cria e retorna uma instância de ThreadingHTTPServer configurada para o SharesIQ."""
    return ThreadingHTTPServer((host, int(porta)), ManipuladorHTTPSharesIQ)


def iniciar_servidor(host="127.0.0.1", porta=8000):
    servidor = criar_servidor(host=host, porta=porta)
    print("=" * 68)
    print(f"SharesIQ — Servidor REST API & Frontend ativo em http://{host}:{porta}")
    print(f"  • Índice da API REST : http://{host}:{porta}/api")
    print(f"  • Health Check       : http://{host}:{porta}/api/health")
    print(f"  • OpenAPI 3.1 Spec   : http://{host}:{porta}/api/openapi.json")
    print(f"  • Resumo do DW       : http://{host}:{porta}/api/dw/resumo")
    print(f"  • Frontend Editorial : http://{host}:{porta}/")
    print("=" * 68)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor SharesIQ...")
    finally:
        servidor.server_close()


def _construir_cli():
    parser = argparse.ArgumentParser(
        description="Inicia o servidor REST API do SharesIQ (Tabelas Operacionais + Data Warehouse)."
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Endereço IP de bind do servidor (padrão: 127.0.0.1).",
    )
    parser.add_argument(
        "--porta",
        type=int,
        default=8000,
        help="Porta TCP do servidor HTTP (padrão: 8000).",
    )
    return parser


if __name__ == "__main__":
    args = _construir_cli().parse_args()
    iniciar_servidor(host=args.host, porta=args.porta)
