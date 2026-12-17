"""Leitura em memória de catálogos físicos exportados pelo PowerDesigner."""
from __future__ import annotations

import argparse
import codecs
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent


def nome_tag(elemento: ET.Element) -> str:
    return elemento.tag.split("}")[-1]


def _filho(elemento: ET.Element, nome: str) -> ET.Element | None:
    return next(
        (item for item in elemento if nome_tag(item) == nome),
        None,
    )


def _texto(elemento: ET.Element, nome: str) -> str | None:
    item = _filho(elemento, nome)
    return item.text if item is not None else None


def recuperar_propriedade(objeto: ET.Element, propriedade: str) -> str:
    valor = _texto(objeto, propriedade)
    return valor or ""


def _booleano(valor: str | None) -> bool | None:
    if valor is None:
        return None
    return valor.strip().lower() in {"1", "true", "yes", "sim"}


def _booleano_ausencia_falsa(objeto: ET.Element, propriedade: str) -> bool:
    elemento = _filho(objeto, propriedade)
    return _booleano(elemento.text if elemento is not None else None) is True


def _inteiro(valor: str | None) -> int | None:
    if valor is None:
        return None
    try:
        return int(valor)
    except ValueError:
        return None


def _decodificar_xml(conteudo: bytes) -> str:
    if conteudo.startswith(codecs.BOM_UTF32_LE) or conteudo.startswith(
        codecs.BOM_UTF32_BE
    ):
        codificacao = "utf-32"
    elif conteudo.startswith(codecs.BOM_UTF16_LE) or conteudo.startswith(
        codecs.BOM_UTF16_BE
    ):
        codificacao = "utf-16"
    elif conteudo.startswith(codecs.BOM_UTF8):
        codificacao = "utf-8-sig"
    else:
        declaracao = re.match(
            rb"\s*<\?xml[^?]*\bencoding\s*=\s*['\"]([^'\"]+)['\"]",
            conteudo[:512],
            re.IGNORECASE,
        )
        codificacao = (
            declaracao.group(1).decode("ascii")
            if declaracao
            else "utf-8"
        )
    return conteudo.decode(codificacao)


def _carregar_raiz_em_memoria(
    caminho: Path,
) -> tuple[ET.Element, list[dict[str, Any]]]:
    conteudo = caminho.read_bytes()
    texto = _decodificar_xml(conteudo)
    problemas: list[dict[str, Any]] = []
    ocorrencias: list[dict[str, Any]] = []
    linha = 1
    coluna = 1
    partes: list[str] = []

    for posicao, caractere in enumerate(texto):
        codigo = ord(caractere)
        valido = (
            codigo in (0x09, 0x0A, 0x0D)
            or 0x20 <= codigo <= 0xD7FF
            or 0xE000 <= codigo <= 0xFFFD
            or 0x10000 <= codigo <= 0x10FFFF
        )
        if valido:
            partes.append(caractere)
        else:
            if len(ocorrencias) < 100:
                ocorrencias.append(
                    {
                        "indice": posicao,
                        "linha": linha,
                        "coluna": coluna,
                        "codigo": f"U+{codigo:04X}",
                    }
                )
        if caractere == "\n":
            linha += 1
            coluna = 1
        else:
            coluna += 1

    texto_limpo = "".join(partes)
    if ocorrencias:
        quantidade = sum(
            1
            for caractere in texto
            if not (
                ord(caractere) in (0x09, 0x0A, 0x0D)
                or 0x20 <= ord(caractere) <= 0xD7FF
                or 0xE000 <= ord(caractere) <= 0xFFFD
                or 0x10000 <= ord(caractere) <= 0x10FFFF
            )
        )
        problemas.append(
            {
                "codigo": "XML001",
                "quantidade": quantidade,
                "ocorrencias": ocorrencias,
                "mensagem": (
                    "Caracteres inválidos para XML 1.0 removidos somente "
                    "da cópia em memória."
                ),
            }
        )

    texto_limpo = re.sub(
        r"(<\?xml\b[^?]*?\bencoding\s*=\s*)(['\"])[^'\"]+\2",
        lambda match: (
            f"{match.group(1)}{match.group(2)}UTF-8{match.group(2)}"
        ),
        texto_limpo,
        count=1,
        flags=re.IGNORECASE,
    )
    raiz = ET.fromstring(texto_limpo.encode("utf-8"))
    return raiz, problemas


def _mapear_objetos(raiz: ET.Element) -> dict[str, ET.Element]:
    return {
        elemento.attrib["Id"]: elemento
        for elemento in raiz.iter()
        if elemento.attrib.get("Id")
    }


def _proprietario(
    objeto: ET.Element,
    objetos_por_id: dict[str, ET.Element],
) -> dict[str, str | None] | None:
    proprietario = _filho(objeto, "Owner")
    if proprietario is None:
        return None
    referencia = next(
        (item.get("Ref") for item in proprietario.iter() if item.get("Ref")),
        None,
    )
    dono = objetos_por_id.get(referencia or "")
    if dono is None:
        return None
    return {
        "id_objeto": dono.get("Id"),
        "object_id": recuperar_propriedade(dono, "ObjectID"),
        "nome": recuperar_propriedade(dono, "Name"),
        "codigo": recuperar_propriedade(dono, "Code"),
    }


def _referencias(container: ET.Element | None) -> list[str]:
    if container is None:
        return []
    return [
        item.get("Ref", "")
        for item in container.iter()
        if nome_tag(item) == "Column" and item.get("Ref")
    ]


def _extrair_chave(
    chave: ET.Element,
    colunas_por_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    refs = _referencias(_filho(chave, "Key.Columns"))
    return {
        "id_objeto": chave.get("Id"),
        "object_id": recuperar_propriedade(chave, "ObjectID"),
        "nome": recuperar_propriedade(chave, "Name"),
        "codigo": recuperar_propriedade(chave, "Code"),
        "constraint_pk": recuperar_propriedade(chave, "ConstraintName"),
        "atributos": [colunas_por_id.get(ref, {}).get("codigo") for ref in refs],
        "atributos_ids": refs,
        "situacao": (
            "identificada"
            if refs and all(colunas_por_id.get(ref) for ref in refs)
            else "referencia_nao_resolvida"
        ),
    }


def recuperar_pk(
    objeto: ET.Element,
    atributos: list[dict[str, Any]],
) -> dict[str, Any]:
    referencia = objeto.find("./{*}PrimaryKey/{*}Key")
    if referencia is None:
        return {
            "situacao": "nao_declarada",
            "codigo": None,
            "atributos": [],
        }

    id_chave = referencia.get("Ref") or referencia.get("Id")
    chave = next(
        (
            item
            for item in objeto.findall("./{*}Keys/{*}Key")
            if id_chave and item.get("Id") == id_chave
        ),
        None,
    )
    if chave is None and referencia.get("Id"):
        chave = referencia
    if chave is None:
        return {
            "situacao": "referencia_nao_resolvida",
            "codigo": None,
            "atributos": [],
        }

    colunas_por_id = {
        atributo["id_objeto"]: atributo
        for atributo in atributos
        if atributo.get("id_objeto")
    }
    return _extrair_chave(chave, colunas_por_id)


def recuperar_ref(objeto: ET.Element, caminho: str) -> str | None:
    elemento = objeto.find(caminho)
    return elemento.get("Ref") if elemento is not None else None


def _extrair_checks(objeto: ET.Element, escopo: str) -> list[dict[str, Any]]:
    expressao = _texto(objeto, "ServerCheckExpression")
    nome = _texto(objeto, "CheckConstraintName")
    if not expressao and not nome:
        return []
    return [
        {
            "nome": nome or "",
            "definicao": expressao,
            "escopo": escopo,
            "definicao_disponivel": expressao is not None,
        }
    ]


def _extrair_indices(
    tabela: ET.Element,
    colunas_por_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    container = _filho(tabela, "Indexes")
    if container is None:
        return []
    indices = []
    for indice in container:
        if nome_tag(indice) != "Index" or not indice.get("Id"):
            continue
        refs: list[str] = []
        index_columns = _filho(indice, "IndexColumns")
        if index_columns is not None:
            for item in index_columns:
                if nome_tag(item) != "IndexColumn":
                    continue
                coluna_ref = recuperar_ref(item, "./{*}Column/{*}Column")
                if coluna_ref is None:
                    coluna_ref = recuperar_ref(item, "./{*}Elements/{*}Column")
                if coluna_ref:
                    refs.append(coluna_ref)
        opcoes = _texto(indice, "PhysicalOptions")
        indices.append(
            {
                "id_objeto": indice.get("Id"),
                "object_id": recuperar_propriedade(indice, "ObjectID"),
                "nome": recuperar_propriedade(indice, "Name"),
                "codigo": recuperar_propriedade(indice, "Code"),
                "unico": _booleano(_texto(indice, "Unique")),
                "colunas_ids": refs,
                "colunas": [
                    colunas_por_id.get(ref, {}).get("codigo") for ref in refs
                ],
                "opcoes_fisicas": opcoes,
                "definicao_disponivel": bool(refs),
            }
        )
    return indices


def recuperar_relacionamentos(
    raiz: ET.Element,
    tabelas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    relacionamentos = []
    tabelas_por_id = {
        tabela["id_objeto"]: tabela
        for tabela in tabelas
        if tabela.get("id_objeto")
    }
    for objeto in raiz.iter():
        if nome_tag(objeto) != "Reference" or not objeto.get("Id"):
            continue
        id_pai = recuperar_ref(objeto, "./{*}ParentTable/{*}Table")
        id_filha = recuperar_ref(objeto, "./{*}ChildTable/{*}Table")
        pai = tabelas_por_id.get(id_pai or "", {})
        filha = tabelas_por_id.get(id_filha or "", {})
        colunas_pai = {
            coluna.get("id_objeto"): coluna.get("codigo")
            for coluna in pai.get("atributos", [])
        }
        colunas_filha = {
            coluna.get("id_objeto"): coluna.get("codigo")
            for coluna in filha.get("atributos", [])
        }
        joins = []
        for join in objeto.findall("./{*}Joins/{*}ReferenceJoin"):
            id_coluna_pai = recuperar_ref(join, "./{*}Object1/{*}Column")
            id_coluna_filha = recuperar_ref(join, "./{*}Object2/{*}Column")
            joins.append(
                {
                    "id_atributo_pai": id_coluna_pai,
                    "id_atributo_filha": id_coluna_filha,
                    "atributo_pai": colunas_pai.get(id_coluna_pai),
                    "atributo_filha": colunas_filha.get(id_coluna_filha),
                }
            )
        resolvido = bool(
            pai
            and filha
            and joins
            and all(item["atributo_pai"] and item["atributo_filha"] for item in joins)
        )
        relacionamentos.append(
            {
                "id_objeto": objeto.get("Id"),
                "object_id": recuperar_propriedade(objeto, "ObjectID"),
                "nome": recuperar_propriedade(objeto, "Name"),
                "codigo": recuperar_propriedade(objeto, "Code"),
                "constraint_fk": (
                    _texto(objeto, "ForeignKeyConstraintName")
                    or _texto(objeto, "ConstraintName")
                    or ""
                ),
                "id_tabela_pai": id_pai,
                "object_id_tabela_pai": pai.get("object_id"),
                "schema_pai": pai.get("schema"),
                "tabela_pai": pai.get("codigo"),
                "owner_pai": pai.get("owner"),
                "id_tabela_filha": id_filha,
                "object_id_tabela_filha": filha.get("object_id"),
                "schema_filha": filha.get("schema"),
                "tabela_filha": filha.get("codigo"),
                "owner_filha": filha.get("owner"),
                "cardinalidade": recuperar_propriedade(objeto, "Cardinality"),
                "regra_exclusao": recuperar_propriedade(objeto, "DeleteConstraint"),
                "regra_atualizacao": recuperar_propriedade(objeto, "UpdateConstraint"),
                "atributos": joins,
                "situacao": "identificado" if resolvido else "referencia_nao_resolvida",
            }
        )
    return relacionamentos


def ler_modelo(arquivo_pdm: str | Path) -> dict[str, Any]:
    """Lê o PDM sem regravá-lo; caracteres XML inválidos são tratados em memória."""
    caminho = Path(arquivo_pdm)
    raiz, problemas = _carregar_raiz_em_memoria(caminho)
    objetos_por_id = _mapear_objetos(raiz)
    modelo = next(
        (objeto for objeto in raiz.iter() if nome_tag(objeto) == "Model"),
        None,
    )
    catalogo: dict[str, Any] = {
        "arquivo_origem": caminho.name,
        "ferramenta": "PowerDesigner",
        "model_object_id": (
            recuperar_propriedade(modelo, "ObjectID")
            if modelo is not None
            else ""
        ),
        "model_name": recuperar_propriedade(modelo, "Name") if modelo is not None else "",
        "model_code": recuperar_propriedade(modelo, "Code") if modelo is not None else "",
        "tabelas": [],
        "relacionamentos": [],
        "problemas_leitura": problemas,
    }

    for objeto in raiz.iter():
        if nome_tag(objeto) != "Table" or not objeto.get("Id"):
            continue
        atributos = []
        colunas_por_id: dict[str, dict[str, Any]] = {}
        container_colunas = _filho(objeto, "Columns")
        if container_colunas is not None:
            for coluna in container_colunas:
                if nome_tag(coluna) != "Column" or not coluna.get("Id"):
                    continue
                tipo = _texto(coluna, "DataType")
                atributos.append(
                    {
                        "id_objeto": coluna.get("Id"),
                        "object_id": recuperar_propriedade(coluna, "ObjectID"),
                        "nome": recuperar_propriedade(coluna, "Name"),
                        "codigo": recuperar_propriedade(coluna, "Code"),
                        "tipo": tipo or "",
                        "comprimento": _inteiro(_texto(coluna, "Length")),
                        "precisao": _inteiro(_texto(coluna, "Precision")),
                        "escala": _inteiro(_texto(coluna, "Scale")),
                        "identity": _booleano_ausencia_falsa(coluna, "Identity"),
                        "obrigatorio": _booleano_ausencia_falsa(
                            coluna,
                            "Column.Mandatory",
                        ),
                        "default": _texto(coluna, "DefaultValue"),
                        "comentario": _texto(coluna, "Comment") or "",
                        "checks": _extrair_checks(coluna, "coluna"),
                    }
                )
                colunas_por_id[coluna.get("Id", "")] = atributos[-1]

        owner = _proprietario(objeto, objetos_por_id)
        schema = owner.get("codigo") if owner else None
        tabela: dict[str, Any] = {
            "id_objeto": objeto.get("Id"),
            "object_id": recuperar_propriedade(objeto, "ObjectID"),
            "schema": schema,
            "owner": owner,
            "owner_object_id": owner.get("object_id") if owner else None,
            "owner_nome": owner.get("nome") if owner else None,
            "owner_codigo": owner.get("codigo") if owner else None,
            "nome": recuperar_propriedade(objeto, "Name"),
            "codigo": recuperar_propriedade(objeto, "Code"),
            "comentario": _texto(objeto, "Comment") or "",
            "descricao": _texto(objeto, "Description") or "",
            "atributos": atributos,
            "chave_primaria": recuperar_pk(objeto, atributos),
            "chaves_unicas": [],
            "checks": _extrair_checks(objeto, "tabela"),
            "indices": _extrair_indices(objeto, colunas_por_id),
        }
        keys_container = _filho(objeto, "Keys")
        primary_ref = recuperar_ref(objeto, "./{*}PrimaryKey/{*}Key")
        if keys_container is not None:
            tabela["chaves_unicas"] = [
                _extrair_chave(chave, colunas_por_id)
                for chave in keys_container
                if nome_tag(chave) == "Key"
                and chave.get("Id")
                and chave.get("Id") != primary_ref
            ]
        catalogo["tabelas"].append(tabela)

    catalogo["relacionamentos"] = recuperar_relacionamentos(
        raiz,
        catalogo["tabelas"],
    )
    catalogo["schemas"] = sorted(
        {
            tabela["schema"]
            for tabela in catalogo["tabelas"]
            if tabela.get("schema")
        }
    )
    return catalogo


def salvar_catalogo(
    catalogo: dict[str, Any],
    destino: str | Path,
) -> Path:
    caminho = Path(destino)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(catalogo, ensure_ascii=False, indent=4) + "\n",
        encoding="utf-8",
    )
    return caminho


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pasta",
        required=True,
        help="Microsserviço configurado em config_local/modelos.json.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=BASE_DIR / "config_local" / "modelos.json",
    )
    parser.add_argument("--saida", type=Path)
    argumentos = parser.parse_args(argv)
    try:
        from gerenciar_modelos import obter_catalogo_selecionado

        catalogo, estado = obter_catalogo_selecionado(
            argumentos.pasta,
            argumentos.config,
        )
        pasta_local = BASE_DIR / "config_local"
        destino = (
            argumentos.saida.resolve()
            if argumentos.saida is not None
            else pasta_local / "catalogos" / f"{argumentos.pasta}.json"
        )
        if not destino.is_relative_to(pasta_local.resolve()):
            raise ValueError("O catálogo deve ser salvo dentro de config_local/.")
        destino = salvar_catalogo(catalogo, destino)
    except (OSError, UnicodeError, ValueError, RuntimeError, ET.ParseError) as erro:
        print(f"PDM003: Não foi possível carregar o modelo selecionado: {erro}")
        return 1

    print(f"Tabelas: {len(catalogo['tabelas'])}")
    print(
        "Colunas: "
        + str(sum(len(tabela["atributos"]) for tabela in catalogo["tabelas"]))
    )
    print(f"Relacionamentos: {len(catalogo['relacionamentos'])}")
    if estado.get("status_leitura") == "FALHA":
        print("ATENÇÃO: foi utilizado o último catálogo válido preservado.")
    for problema in catalogo["problemas_leitura"]:
        print(
            f"{problema['codigo']}: {problema['mensagem']} "
            f"({problema['quantidade']} caractere(s))"
        )
    print(f"Catálogo gerado: {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
