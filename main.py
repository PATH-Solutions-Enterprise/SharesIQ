from repositories.empresa_repository import criar_empresa
from repositories.ativo_repository import criar_ativo
from repositories.cotacao_repository import criar_cotacao


def main():
    empresa_id = criar_empresa(
        nome="Empresa Teste",
        setor="Tecnologia"
    )

    print(f"Empresa criada: {empresa_id}")

    ativo_id = criar_ativo(
        empresa_id=empresa_id,
        ticker="TEST3"
    )

    print(f"Ativo criado: {ativo_id}")

    cotacao_id = criar_cotacao(
        ativo_id=ativo_id,
        data="2026-09-18",
        abertura=10.00,
        maxima=10.50,
        minima=9.80,
        fechamento=10.30,
        volume=1500000,
        quantidade_negocios=25000
    )

    print(f"Cotação criada: {cotacao_id}")


if __name__ == "__main__":
    main()