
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
        "nome": recuperar_propriedade(chave, "Name"),
        "constraint_pk": recuperar_propriedade(chave, "ConstraintName"),
        "object_id": recuperar_propriedade(chave, "ObjectID"),
        "quantidade_referencias": len(refs),
        "atributos": [
            por_id.get(ref) for ref in refs
        ]
    }


def recuperar_ref(objeto, caminho):
    """Recupera o identificador de uma referência XML."""

    elemento = objeto.find(caminho)

    if elemento is not None:
        return elemento.get("Ref")

    return None


def recuperar_relacionamentos(raiz, tabelas):
    """Recupera os relacionamentos do modelo físico."""

    relacionamentos = []

    # Indexa as tabelas pelos identificadores internos
    tabelas_por_id = {
        tabela["id_objeto"]: tabela
        for tabela in tabelas
    }

    # Percorre os relacionamentos do PDM
    for objeto in raiz.iter():

        if nome_tag(objeto) != "Reference":
            continue

        if "Id" not in objeto.attrib:
            continue

        id_pai = recuperar_ref(
            objeto, "./{*}ParentTable/{*}Table"
        )

        id_filha = recuperar_ref(
            objeto, "./{*}ChildTable/{*}Table"
        )

        pai = tabelas_por_id.get(id_pai, {})
        filha = tabelas_por_id.get(id_filha, {})

        relacionamento = {
            "id_objeto": objeto.get("Id"),
            "object_id": recuperar_propriedade(objeto, "ObjectID"),
            "id_tabela_pai": id_pai,
            "id_tabela_filha": id_filha,
            "nome": recuperar_propriedade(objeto, "Name"),
            "codigo": recuperar_propriedade(objeto, "Code"),
            "constraint_fk": recuperar_propriedade(
                objeto, "ForeignKeyConstraintName"
            ),
            "tabela_pai": pai.get("codigo"),
            "tabela_filha": filha.get("codigo"),
            "cardinalidade": recuperar_propriedade(
                objeto, "Cardinality"
            ),
            "regra_exclusao": recuperar_propriedade(
                objeto, "DeleteConstraint"
            ),
            "regra_atualizacao": recuperar_propriedade(
                objeto, "UpdateConstraint"
            ),
            "atributos": []
        }

        colunas_pai = {
            coluna["id_objeto"]: coluna["codigo"]
            for coluna in pai.get("atributos", [])
        }

        colunas_filha = {
            coluna["id_objeto"]: coluna["codigo"]
            for coluna in filha.get("atributos", [])
        }

        # Recupera os atributos do relacionamento
        for join in objeto.findall(
            "./{*}Joins/{*}ReferenceJoin"
        ):

            id_coluna_pai = recuperar_ref(
                join, "./{*}Object1/{*}Column"
            )

            id_coluna_filha = recuperar_ref(
                join, "./{*}Object2/{*}Column"
            )

            relacionamento["atributos"].append({
                "id_atributo_pai": id_coluna_pai,
                "id_atributo_filha": id_coluna_filha,
                "atributo_pai": colunas_pai.get(
                    id_coluna_pai
                ),
                "atributo_filha": colunas_filha.get(
                    id_coluna_filha
                )
            })

        resolvido = (
            relacionamento["tabela_pai"]
            and relacionamento["tabela_filha"]
            and relacionamento["atributos"]
            and all(
                item["atributo_pai"]
                and item["atributo_filha"]
                for item in relacionamento["atributos"]
            )
        )

        relacionamento["situacao"] = (
            "identificado" if resolvido
            else "referencia_nao_resolvida"
        )

        relacionamentos.append(relacionamento)

    return relacionamentos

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

    # Recupera os relacionamentos do modelo
    catalogo["relacionamentos"] = recuperar_relacionamentos(
        raiz,
        catalogo["tabelas"]
    )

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
        print(
        f"Total de relacionamentos: "
        f"{len(catalogo['relacionamentos'])}"
)
        print(f"Catálogo gerado: {destino}")

    except FileNotFoundError:
        print("PDM001: Arquivo não encontrado.")
        raise SystemExit(1)

    except ET.ParseError as erro:
        print(f"PDM002: XML inválido: {erro}")
        raise SystemExit(1)
