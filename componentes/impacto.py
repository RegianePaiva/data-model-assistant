"""Análise de impacto sobre o modelo selecionado pelo gerenciador central."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from gerenciar_modelos import CONFIG_PADRAO, obter_catalogo_selecionado


def analisar_impacto(
    catalogo: dict[str, Any],
    tabela: str,
) -> list[dict[str, Any]]:
    """Identifica os relacionamentos que dependem diretamente da tabela."""
    return [
        relacionamento
        for relacionamento in catalogo.get("relacionamentos", [])
        if relacionamento.get("tabela_pai") == tabela
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pasta",
        required=True,
        help="Microsserviço configurado em config_local/modelos.json.",
    )
    parser.add_argument("--tabela", help="Código da tabela a analisar.")
    parser.add_argument("--config", type=Path, default=CONFIG_PADRAO)
    argumentos = parser.parse_args(argv)

    try:
        catalogo, estado = obter_catalogo_selecionado(
            argumentos.pasta,
            argumentos.config,
        )
    except (OSError, UnicodeError, ValueError, RuntimeError) as erro:
        print(f"IMPACTO001: Não foi possível carregar o modelo selecionado: {erro}")
        return 2

    if estado.get("status_leitura") == "FALHA":
        print(
            "ATENÇÃO: a sincronização falhou; a análise usa o último catálogo "
            "válido preservado."
        )

    tabela = argumentos.tabela or input("Informe o código da tabela: ").strip()
    correspondencias = [
        item for item in catalogo.get("tabelas", [])
        if item.get("codigo") == tabela
    ]
    if len(correspondencias) != 1:
        print("Tabela não encontrada ou código ambíguo.")
        return 1

    impactos = analisar_impacto(catalogo, tabela)
    print(f"\nModelo: {catalogo.get('arquivo_origem', argumentos.pasta)}")
    print(f"Tabela analisada: {tabela}")
    print("\n--- Análise de impacto ---")
    for impacto in impactos:
        print(f"\nRelacionamento: {impacto.get('codigo')}")
        print(f"Tabela dependente: {impacto.get('tabela_filha')}")
        for atributo in impacto.get("atributos", []):
            print(f"Atributo pai: {atributo.get('atributo_pai')}")
            print(f"Atributo filho: {atributo.get('atributo_filha')}")

    print(f"\nTotal de relacionamentos: {len(impactos)}")
    if any(
        relacionamento.get("situacao") != "identificado"
        for relacionamento in catalogo.get("relacionamentos", [])
    ):
        print("Atenção: existem referências não resolvidas.")
        print("A análise pode estar incompleta.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
