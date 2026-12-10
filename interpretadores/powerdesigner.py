
from pathlib import Path
import xml.etree.ElementTree as ET
import json

BASE_DIR = Path(__file__).resolve().parent.parent


def nome_tag(elemento):
    return elemento.tag.split("}")[-1]


def recuperar_propriedade(objeto, propriedade):

    for elemento in objeto:

        if nome_tag(elemento) == propriedade:
            return elemento.text or ""

    return ""

"""Essa função será responsável exclusivamente pela recuperação das chaves primárias."""

def recuperar_pk(objeto, atributos):

    referencia = objeto.find(
        "./{*}PrimaryKey/{*}Key"
    )

    if referencia is None:
        return {
            "situacao": "nao_declarada",
            "codigo": None,
            "atributos": []
        }

    id_chave = (
        referencia.get("Ref") or referencia.get("Id")
    )

    chave = next(
        (
            item
            for item in objeto.findall("./{*}Keys/{*}Key")
            if id_chave and item.get("Id") == id_chave
        ),
        None
    )

    if chave is None and referencia.get("Id"):
        chave = referencia

    if chave is None:
        return {
            "situacao": "referencia_nao_resolvida",
            "codigo": None,
            "atributos": []
        }

    por_id = {
        atributo["id_objeto"]: atributo["codigo"]
        for atributo in atributos
    }

    refs = [
        coluna.get("Ref")
        for coluna in chave.findall(
            "./{*}Key.Columns/{*}Column"
        )
    ]

    resolvida = refs and all(
        por_id.get(ref) for ref in refs
    )

    return {
        "situacao": (
            "identificada" if resolvida
            else "referencia_nao_resolvida"
        ),
        "codigo": recuperar_propriedade(chave, "Code"),
        "atributos": [
            por_id.get(ref) for ref in refs
        ]
    }

def ler_modelo(arquivo_pdm):

    arvore = ET.parse(arquivo_pdm)
    raiz = arvore.getroot()

    catalogo = {
        "arquivo_origem": arquivo_pdm.name,
        "ferramenta": "PowerDesigner",
        "tabelas": []
    }

    for objeto in raiz.iter():

        if nome_tag(objeto) != "Table":
            continue

        if "Id" not in objeto.attrib:
            continue

        tabela = {
            "id_objeto": objeto.attrib.get("Id"),
            "object_id": recuperar_propriedade(
                objeto, "ObjectID"
            ),
            "nome": recuperar_propriedade(objeto, "Name"),
            "codigo": recuperar_propriedade(objeto, "Code"),
            "comentario": recuperar_propriedade(objeto, "Comment"),
            "descricao": recuperar_propriedade(objeto, "Description"),
            "atributos": []
        }

        for colecao in objeto:

            if nome_tag(colecao) != "Columns":
                continue

            for coluna in colecao:

                if nome_tag(coluna) != "Column":
                    continue

                if "Id" not in coluna.attrib:
                    continue

                atributo = {
                    "id_objeto": coluna.attrib.get("Id"),
                    "object_id": recuperar_propriedade(
                        coluna, "ObjectID"
                    ),
                    "nome": recuperar_propriedade(coluna, "Name"),
                    "codigo": recuperar_propriedade(coluna, "Code"),
                    "tipo": recuperar_propriedade(coluna, "DataType"),
                    "comentario": recuperar_propriedade(coluna, "Comment"),
                    "descricao": recuperar_propriedade(coluna, "Description")
                }

                tabela["atributos"].append(atributo)
        
    # Recupera a chave primária da tabela
        tabela["chave_primaria"] = recuperar_pk(
            objeto,
            tabela["atributos"]
        )

    # Adiciona a tabela ao catálogo
        catalogo["tabelas"].append(tabela)

    return catalogo


def salvar_catalogo(catalogo, destino):

    with destino.open("w", encoding="utf-8") as arquivo:

        json.dump(
            catalogo,
            arquivo,
            ensure_ascii=False,
            indent=4
        )


if __name__ == "__main__":

    arquivo_pdm = BASE_DIR / "modelos" / "modelo_teste.pdm"

    destino = BASE_DIR / "modelos" / "catalogo.json"

    try:

        catalogo = ler_modelo(arquivo_pdm)

        salvar_catalogo(catalogo, destino)

        total_tabelas = len(catalogo["tabelas"])

        total_atributos = sum(
            len(tabela["atributos"])
            for tabela in catalogo["tabelas"]
        )

        print("\n--- Catálogo de metadados ---")
        print(f"Total de tabelas: {total_tabelas}")
        print(f"Total de atributos: {total_atributos}")
        print(f"Catálogo gerado: {destino}")

    except FileNotFoundError:
        print("PDM001: Arquivo não encontrado.")
        raise SystemExit(1)

    except ET.ParseError as erro:
        print(f"PDM002: XML inválido: {erro}")
        raise SystemExit(1)
