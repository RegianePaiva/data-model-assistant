
from pathlib import Path
import json
import sys

BASE_DIR = Path(__file__).resolve().parent.parent


def analisar_impacto(catalogo, tabela):

    """
    Identifica os relacionamentos que dependem
    diretamente da tabela informada.
    """

    impactos = []

    for relacionamento in catalogo["relacionamentos"]:

        if relacionamento["tabela_pai"] == tabela:

            impactos.append(relacionamento)

    return impactos


if __name__ == "__main__":

    arquivo = BASE_DIR / "modelos" / "catalogo.json"

    with arquivo.open(encoding="utf-8") as f:
        catalogo = json.load(f)

    tabela = input("Informe o código da tabela: ").strip()

    correspondencias = [
        item for item in catalogo["tabelas"]
        if item["codigo"] == tabela
    ]

    if len(correspondencias) != 1:
        print("Tabela não encontrada ou código ambíguo.")
        sys.exit(1)

    impactos = analisar_impacto(catalogo, tabela)

    print("\n--- Análise de impacto ---")
    print(f"Tabela analisada: {tabela}")

    for impacto in impactos:

        print(f"\nRelacionamento: {impacto['codigo']}")
        print(f"Tabela dependente: {impacto['tabela_filha']}")

        for atributo in impacto["atributos"]:

            print(
                f"Atributo pai: "
                f"{atributo['atributo_pai']}"
            )

            print(
                f"Atributo filho: "
                f"{atributo['atributo_filha']}"
            )

    print(f"\nTotal de relacionamentos: {len(impactos)}")

    if any(
        r["situacao"] != "identificado"
        for r in catalogo["relacionamentos"]
    ):
        print("Atenção: existem referências não resolvidas.")
        print("A análise pode estar incompleta.")
