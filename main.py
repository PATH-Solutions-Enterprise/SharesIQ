import json

from etl.coletar_bcb import integralizar_base_bcb


def main():
    print("=" * 68)
    print("SharesIQ — Integralização da Base Macroeconômica (API SGS / BCB)")
    print("=" * 68)

    resultado = integralizar_base_bcb(
        anos_historico=10,
        modo_incremental=False,
        sincronizar_dw=True,
    )

    print("\n=== Resumo das Bases Integralizadas (public + dw) ===")
    print(json.dumps(resultado, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
