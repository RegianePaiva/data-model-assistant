"""Compara catálogos PDM e PostgreSQL por identidade física e sem descartes."""
from __future__ import annotations

import csv
import fnmatch
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .comparador import (
    _normalizar_expressao,
    _parse_tipo,
    comparar_catalogos,
)
from .escopo import owner_em_elaboracao, owners_em_elaboracao_configurados
from .objetos_sql import ROTULOS, comparar_objetos, inventariar
from .perfis import PERFIS, perfil, politica, validar_politicas
from .metodos_indices import comparar_indices, descrever


EntityKey = tuple[str, str, str, str]
FieldKey = tuple[EntityKey, str]
CATEGORIAS_SCHEMA = {
    *PERFIS, "replicacao", "nao_classificada",
    "negocio",
    "sincronizacao",
    "auditoria",
    "em_elaboracao",
    "nao_classificado",
}
MODALIDADES = {
    "baseline_postgresql": ("baseline", "postgresql", True),
    "elaboracao_postgresql": ("elaboracao", "postgresql", True),
    "baseline_elaboracao": ("baseline", "elaboracao", False),
}
TIPOS_COMPRIMENTO = {"varchar", "char", "bit", "varbit"}
TIPOS_PRECISAO = {"numeric", "time", "timetz", "timestamp", "timestamptz"}
PROPRIEDADES_DOCUMENTACAO = {"comentario"}


@dataclass(frozen=True)
class Valor:
    valor: Any
    avaliado: bool = True
    motivo: str = ""
    aplicavel: bool = True


@dataclass
class CatalogoNormalizado:
    entidades: dict[EntityKey, dict[str, Valor]]
    schemas: set[str]
    tabelas_em_elaboracao: set[tuple[str, str]]
    tabelas_sem_owner: set[tuple[str, str]]
    inventario_em_elaboracao: list[dict[str, Any]]
    tabelas_por_chave: dict[tuple[str, str], dict[str, Any]]


def carregar_classificacoes_schemas(caminho: Path) -> dict[str, Any]:
    with caminho.open(encoding="utf-8-sig") as arquivo:
        dados = json.load(arquivo)
    if not isinstance(dados, dict):
        raise ValueError("A configuração de schemas precisa ser um objeto JSON.")
    classificacoes = dados.get("classificacoes")
    if not isinstance(classificacoes, dict):
        raise ValueError("A configuração precisa conter o objeto 'classificacoes'.")
    for schema, categoria in classificacoes.items():
        if not isinstance(schema, str) or not schema:
            raise ValueError("Cada classificação precisa ter um padrão de schema.")
        if categoria not in CATEGORIAS_SCHEMA:
            raise ValueError(
                f"Categoria de schema inválida para {schema!r}: {categoria!r}."
            )
    padrao = dados.get("padrao", "nao_classificado")
    if padrao not in CATEGORIAS_SCHEMA:
        raise ValueError(f"Categoria padrão de schema inválida: {padrao!r}.")
    for bloco in ("perfis", "tabelas"):
        if not isinstance(dados.get(bloco, {}), dict):
            raise ValueError(f"{bloco} deve ser um objeto.")
        for chave, regra in dados.get(bloco, {}).items():
            if not isinstance(regra, dict) or (bloco == "tabelas" and chave.count(".") != 1):
                raise ValueError(f"Regra inválida em {bloco}: {chave}")
            if bloco == "perfis" and chave not in PERFIS:
                raise ValueError(f"Perfil inválido: {chave}")
            if "perfil" in regra:
                perfil(regra["perfil"])
            if "origem" in regra and (not isinstance(regra["origem"], str)
                                      or regra["origem"].count(".") != 1):
                raise ValueError(f"Origem inválida em {chave}. Use schema.tabela.")
            for campo in ("campos", "tecnicos"):
                mapa = regra.get(campo, {})
                if not isinstance(mapa, dict) or not all(isinstance(v, str) and v for v in mapa.values()):
                    raise ValueError(f"Mapeamento inválido em {chave}.{campo}")
            for campo in ("identificadores", "copiados", "ids_tecnicos", "permitir_geracao"):
                valores = regra.get(campo, [])
                if not isinstance(valores, list) or not all(isinstance(v, str) for v in valores):
                    raise ValueError(f"Lista inválida em {chave}.{campo}")
    return {**dados, "padrao": padrao}


def classificar_schema(schema: str, configuracao: dict[str, Any]) -> str:
    classificacoes = configuracao["classificacoes"]
    if schema in classificacoes:
        return classificacoes[schema]
    padroes = sorted(
        (item for item in classificacoes if "*" in item or "?" in item),
        key=len,
        reverse=True,
    )
    for padrao in padroes:
        if fnmatch.fnmatchcase(schema, padrao):
            return classificacoes[padrao]
    return configuracao["padrao"]


def _adicionar(
    entidades: dict[EntityKey, dict[str, Valor]],
    chave: EntityKey,
    propriedade: str,
    valor: Any,
    *,
    avaliado: bool = True,
    motivo: str = "",
    aplicavel: bool = True,
) -> None:
    entidades.setdefault(chave, {})[propriedade] = Valor(
        valor,
        avaliado,
        motivo,
        aplicavel,
    )


def _identidade_tabela(tabela: dict[str, Any]) -> tuple[str, str]:
    schema = tabela.get("schema")
    nome = tabela.get("codigo") or tabela.get("nome")
    return (
        schema.strip() if isinstance(schema, str) and schema.strip() else "<SEM_OWNER>",
        nome.strip() if isinstance(nome, str) else "",
    )


def _normalizar_default(valor: Any, tipo_original: Any = None) -> Any:
    tipo = str(tipo_original or "").strip().casefold()
    texto = _normalizar_expressao(valor)
    if tipo in {"serial", "serial2", "serial4", "serial8", "smallserial", "bigserial"}:
        return "SEQUENCE_DEFAULT"
    if texto and re.match(r"^(?:pg_catalog\.)?nextval\s*\(", texto, re.I):
        return "SEQUENCE_DEFAULT"
    if tipo in {"bool", "boolean"} and texto:
        booleano = texto.casefold()
        if booleano in {"true", "false"}:
            return booleano
    return texto


def _normalizar_comentario_comparacao(valor: Any) -> Any:
    if not isinstance(valor, str):
        return valor
    return " ".join(valor.split())


def _geracao_pdm(coluna: dict[str, Any]) -> Valor | None:
    tipo = str(coluna.get("tipo") or "").strip().casefold()
    if tipo in {"serial", "serial2", "serial4", "serial8", "smallserial", "bigserial"}:
        return Valor("sequence")
    if coluna.get("identity") is True:
        return Valor("identity")
    default = str(coluna.get("default") or "").strip().casefold()
    if re.match(r"^(?:pg_catalog\.)?nextval\s*\(", default):
        return Valor("sequence")
    if coluna.get("identity") is False:
        return Valor("nenhuma")
    return None


def _geracao_postgresql(coluna: dict[str, Any]) -> tuple[Valor, Valor]:
    identidade = coluna.get("identity")
    if identidade == "a":
        return Valor("identity"), Valor("always")
    if identidade == "d":
        return Valor("identity"), Valor("by_default")
    default = str(coluna.get("default") or "").strip().casefold()
    if re.match(r"^(?:pg_catalog\.)?nextval\s*\(", default):
        return Valor("sequence"), Valor(
            None,
            aplicavel=False,
            motivo="O modo de identidade só se aplica quando ambas as colunas são IDENTITY.",
        )
    return Valor("nenhuma"), Valor(
        None,
        aplicavel=False,
        motivo="O modo de identidade só se aplica quando ambas as colunas são IDENTITY.",
    )


def _valores_coluna(
    entidade: EntityKey,
    coluna: dict[str, Any],
    entidades: dict[EntityKey, dict[str, Valor]],
    *,
    banco: bool,
) -> None:
    _adicionar(entidades, entidade, "existencia", True)
    tipo = coluna.get("tipo")
    tipo_parseado = _parse_tipo(tipo, coluna, origem_pdm=not banco)
    familia = tipo_parseado.get("familia")
    _adicionar(
        entidades,
        entidade,
        "tipo",
        familia,
        avaliado=familia is not None,
        motivo="O tipo não foi extraído." if familia is None else "",
    )

    if familia is not None:
        base = familia.rstrip("[]")
        for propriedade in ("comprimento", "precisao", "escala"):
            aplicavel = (
                propriedade == "comprimento" and base in TIPOS_COMPRIMENTO
            ) or (
                propriedade in {"precisao", "escala"}
                and base == "numeric"
            ) or (
                propriedade == "precisao"
                and base in TIPOS_PRECISAO - {"numeric"}
            )
            if aplicavel:
                _adicionar(
                    entidades,
                    entidade,
                    propriedade,
                    tipo_parseado[propriedade],
                    avaliado=tipo_parseado.get("dimensoes_avaliadas", True),
                    motivo=tipo_parseado.get("motivo_dimensoes", ""),
                )

    obrigatorio = coluna.get("obrigatorio")
    _adicionar(
        entidades,
        entidade,
        "obrigatoriedade",
        bool(obrigatorio) if obrigatorio is not None else None,
        avaliado=obrigatorio is not None,
        motivo=(
            "A obrigatoriedade não foi extraída."
            if obrigatorio is None
            else ""
        ),
    )

    tipo_original = coluna.get("tipo")
    default_disponivel = "default" in coluna
    default = _normalizar_default(coluna.get("default"), tipo_original)
    _adicionar(
        entidades,
        entidade,
        "default",
        default,
        avaliado=default_disponivel,
        motivo="O default não foi extraído." if not default_disponivel else "",
    )

    geracao = _geracao_postgresql(coluna) if banco else None
    if banco:
        estrategia, modo = geracao
        _adicionar(entidades, entidade, "geracao", estrategia.valor)
        _adicionar(
            entidades,
            entidade,
            "modo_geracao",
            modo.valor,
            avaliado=modo.avaliado,
            motivo=modo.motivo,
            aplicavel=modo.aplicavel,
        )
    else:
        estrategia_pdm = _geracao_pdm(coluna)
        if estrategia_pdm is not None:
            _adicionar(entidades, entidade, "geracao", estrategia_pdm.valor)
            if estrategia_pdm.valor == "identity":
                _adicionar(
                    entidades,
                    entidade,
                    "modo_geracao",
                    None,
                    avaliado=False,
                    motivo=(
                        "O PDM informa Identity, mas não extrai ALWAYS/BY DEFAULT."
                    ),
                )
            else:
                _adicionar(
                    entidades,
                    entidade,
                    "modo_geracao",
                    None,
                    aplicavel=False,
                    motivo=(
                        "O modo de identidade só se aplica quando ambas as colunas são IDENTITY."
                    ),
                )

    _adicionar(
        entidades,
        entidade,
        "comentario",
        coluna.get("comentario"),
        avaliado="comentario" in coluna,
        motivo="O comentário da coluna não foi extraído."
        if "comentario" not in coluna
        else "",
    )


def _registrar_objetos(tabela, chave, entidades, relacionamentos=None):
    for tipo, objetos, indices in inventariar(tabela, *chave, relacionamentos):
        entidade = (*chave, tipo, tipo.replace("_", " "))
        _adicionar(entidades, entidade, "definicoes", objetos,
                   avaliado=objetos is not None and not any(o.pendencia for o in objetos))
        if tipo == "INDEX":
            banco = relacionamentos is None
            _adicionar(entidades, entidade, "metodos",
                       [descrever(i, banco) for i in indices] or None,
                       avaliado=objetos is not None, aplicavel=objetos is None or bool(indices),
                       motivo="Inventário de índices indisponível." if objetos is None
                       else "Não há índices independentes para comparar.")


def _normalizar_catalogo(
    catalogo: dict[str, Any],
    *,
    banco: bool,
    owners_em_elaboracao: set[str],
    config=None,
) -> CatalogoNormalizado:
    entidades: dict[EntityKey, dict[str, Valor]] = {}
    schemas: set[str] = set()
    tabelas_em_elaboracao: set[tuple[str, str]] = set()
    tabelas_sem_owner: set[tuple[str, str]] = set()
    inventario_em_elaboracao: list[dict[str, Any]] = []
    tabelas_por_chave: dict[tuple[str, str], dict[str, Any]] = {}

    if banco:
        for schema_info in catalogo.get("schemas", []):
            schema = schema_info.get("nome")
            if not isinstance(schema, str) or not schema:
                continue
            schemas.add(schema)
            for tabela in schema_info.get("tabelas", []):
                nome = tabela.get("nome")
                if not isinstance(nome, str) or not nome:
                    continue
                chave_tabela = (schema, nome)
                tabelas_por_chave[chave_tabela] = tabela
                entidade_tabela = (schema, nome, "TABELA", nome)
                _adicionar(entidades, entidade_tabela, "existencia", True)
                _adicionar(
                    entidades,
                    entidade_tabela,
                    "comentario",
                    tabela.get("comentario"),
                    avaliado="comentario" in tabela,
                    motivo="O comentário da tabela não foi extraído."
                    if "comentario" not in tabela
                    else "",
                )
                for coluna in tabela.get("colunas", []):
                    nome_coluna = coluna.get("nome")
                    if not isinstance(nome_coluna, str) or not nome_coluna:
                        continue
                    chave_coluna = (schema, nome, "COLUNA", nome_coluna)
                    _valores_coluna(
                        chave_coluna,
                        coluna,
                        entidades,
                        banco=True,
                    )

                _registrar_objetos(tabela, chave_tabela, entidades)
        return CatalogoNormalizado(
            entidades,
            schemas,
            tabelas_em_elaboracao,
            tabelas_sem_owner,
            inventario_em_elaboracao,
            tabelas_por_chave,
        )

    tabelas = catalogo.get("tabelas", [])
    relacionamentos = catalogo.get("relacionamentos", [])
    for tabela in tabelas:
        schema, nome = _identidade_tabela(tabela)
        if not nome:
            continue
        chave_tabela = (schema, nome)
        tabelas_por_chave[chave_tabela] = tabela
        if schema != "<SEM_OWNER>":
            schemas.add(schema)
        else:
            tabelas_sem_owner.add(chave_tabela)
        em_elaboracao = owner_em_elaboracao(tabela, owners_em_elaboracao)
        if config:
            regra = politica(config, schema, nome, classificar_schema(schema, config))
            em_elaboracao = em_elaboracao or regra["perfil"] == "EM_ELABORACAO"
        if em_elaboracao:
            tabelas_em_elaboracao.add(chave_tabela)
            inventario_em_elaboracao.append(
                {
                    "schema": schema,
                    "tabela": nome,
                    "object_id": tabela.get("object_id"),
                    "owner": tabela.get("owner"),
                    "owner_object_id": tabela.get("owner_object_id"),
                    "colunas": [
                        {
                            "coluna": coluna.get("codigo"),
                            "object_id": coluna.get("object_id"),
                            "tipo": coluna.get("tipo"),
                        }
                        for coluna in tabela.get("atributos", [])
                    ],
                    "status": "OWNER_EM_ELABORACAO",
                }
            )

        entidade_tabela = (schema, nome, "TABELA", nome)
        _adicionar(entidades, entidade_tabela, "existencia", True)
        _adicionar(
            entidades,
            entidade_tabela,
            "comentario",
            tabela.get("comentario"),
            avaliado="comentario" in tabela,
            motivo="O comentário da tabela não foi extraído."
            if "comentario" not in tabela
            else "",
        )
        for coluna in tabela.get("atributos", []):
            nome_coluna = coluna.get("codigo")
            if not isinstance(nome_coluna, str) or not nome_coluna:
                continue
            chave_coluna = (schema, nome, "COLUNA", nome_coluna)
            _valores_coluna(
                chave_coluna,
                coluna,
                entidades,
                banco=False,
            )

        _registrar_objetos(tabela, chave_tabela, entidades, relacionamentos)

    return CatalogoNormalizado(
        entidades,
        schemas,
        tabelas_em_elaboracao,
        tabelas_sem_owner,
        inventario_em_elaboracao,
        tabelas_por_chave,
    )


def _render_valor(valor: Valor | None, entidade_presente: bool) -> dict[str, Any]:
    if not entidade_presente:
        return {"valor": None, "estado": "AUSENTE"}
    if valor is not None and not valor.aplicavel:
        return {
            "valor": None,
            "estado": "NAO_APLICAVEL",
            "motivo": valor.motivo,
        }
    if valor is None or not valor.avaliado:
        return {
            "valor": None,
            "estado": "NAO_AVALIADO",
            "motivo": (
                valor.motivo if valor is not None else "A propriedade não foi extraída."
            ),
        }
    return {"valor": valor.valor, "estado": "AVALIADO"}


def _valores_iguais(esquerda: Any, direita: Any) -> bool:
    return json.dumps(
        esquerda,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ) == json.dumps(
        direita,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _comparar_modalidade(
    nome_modalidade: str,
    fonte_a: str,
    fonte_b: str,
    deployment: bool,
    fontes: dict[str, CatalogoNormalizado | None],
    pasta: str,
    classificacoes: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    catalogo_a = fontes[fonte_a]
    catalogo_b = fontes[fonte_b]
    if catalogo_a is None or catalogo_b is None:
        ausente = fonte_a if catalogo_a is None else fonte_b
        return {
            "status": "NAO_APLICA",
            "motivo": f"Não há catálogo para a fonte {ausente}.",
            "quantidade_diferencas": 0,
            "quantidade_nao_avaliadas": 0,
            "quantidade_nao_aplicaveis": 0,
        }, []

    chaves = set(catalogo_a.entidades) | set(catalogo_b.entidades)
    resultados: list[dict[str, Any]] = []
    auditoria_indices = []
    schemas_escopo: set[str] = set()
    if fonte_a != "postgresql":
        schemas_escopo.update(catalogo_a.schemas)
    if fonte_b != "postgresql":
        schemas_escopo.update(catalogo_b.schemas)
    fonte_catalogos = {
        nome: catalogo
        for nome, catalogo in fontes.items()
        if catalogo is not None
    }
    for chave in sorted(chaves):
        schema, tabela, tipo_objeto, objeto = chave
        if schema == "<SEM_OWNER>" or schema not in schemas_escopo:
            continue
        tabela_key = (schema, tabela)
        if deployment and politica(classificacoes, schema, tabela, classificar_schema(
                schema, classificacoes))["perfil"] == "EM_ELABORACAO":
            continue
        if deployment and (
            tabela_key in catalogo_a.tabelas_em_elaboracao
            or tabela_key in catalogo_b.tabelas_em_elaboracao
        ):
            continue
        if deployment and (
            tabela_key in catalogo_a.tabelas_sem_owner
            or tabela_key in catalogo_b.tabelas_sem_owner
        ):
            continue

        campos_a = catalogo_a.entidades.get(chave)
        campos_b = catalogo_b.entidades.get(chave)
        if tipo_objeto != "TABELA":
            chave_tabela = (schema, tabela, "TABELA", tabela)
            if (
                chave_tabela not in catalogo_a.entidades
                or chave_tabela not in catalogo_b.entidades
            ):
                continue
        presente_a = campos_a is not None
        presente_b = campos_b is not None
        propriedades = set(campos_a or {}) | set(campos_b or {})
        for propriedade in sorted(propriedades):
            if propriedade == "existencia":
                valor_a = Valor(presente_a)
                valor_b = Valor(presente_b)
            else:
                if not presente_a or not presente_b:
                    continue
                valor_a = (campos_a or {}).get(propriedade)
                valor_b = (campos_b or {}).get(propriedade)

            if propriedade == "definicoes":
                colecoes = {}
                for fonte, cat in fonte_catalogos.items():
                    campo = cat.entidades.get(chave, {}).get(propriedade)
                    colecoes[fonte] = campo.valor if campo else None
                for codigo, cols, status, motivo, pares in comparar_objetos(
                        tipo_objeto, colecoes, fonte_a, fonte_b):
                    linha = dict(microsservico=pasta, schema=schema, tabela=tabela,
                                 categoria_schema=classificar_schema(schema, classificacoes),
                                 coluna=", ".join(cols) or None, objeto=codigo, tipo_objeto=tipo_objeto,
                                 propriedade=propriedade, modalidade=nome_modalidade,
                                 classificacao=status, motivo=motivo)
                    for fonte in fontes:
                        sufixo = "em_elaboracao" if fonte == "elaboracao" else fonte
                        obj = pares.get(fonte)
                        estado = "AVALIADO" if obj and obj.sql else "AUSENTE"
                        if fontes[fonte] is None:
                            estado = "NAO_APLICA"
                        elif colecoes.get(fonte) is None or (obj and not obj.sql):
                            estado = "NAO_AVALIADO"
                        linha["valor_" + sufixo] = obj.sql if obj else None
                        linha["estado_" + sufixo] = estado
                    resultados.append(linha)
                continue

            if (propriedade == "metodos" and valor_a and valor_b
                    and valor_a.avaliado and valor_b.avaliado
                    and (valor_a.valor or valor_b.valor)):
                listas = {}
                for fonte, cat in fonte_catalogos.items():
                    campo = cat.entidades.get(chave, {}).get("metodos")
                    if campo and campo.avaliado:
                        listas[fonte] = campo.valor or []
                for codigo, status, motivo, pares in comparar_indices(listas, fonte_a, fonte_b):
                    registro = {"schema": schema, "tabela": tabela, "objeto": codigo,
                                "classificacao": status, "motivo": motivo, "fontes": pares}
                    auditoria_indices.append(registro)
                    if status == "IGUAL":
                        continue
                    linha = {
                        "microsservico": pasta, "schema": schema, "tabela": tabela,
                        "categoria_schema": classificar_schema(schema, classificacoes),
                        "coluna": None, "tipo_objeto": "INDEX", "objeto": codigo,
                        "propriedade": propriedade, "modalidade": nome_modalidade,
                        "classificacao": status, "motivo": motivo, "evidencia_indices": pares,
                    }
                    for fonte in fontes:
                        sufixo = "em_elaboracao" if fonte == "elaboracao" else fonte
                        indice = pares.get(fonte)
                        linha["valor_" + sufixo] = indice["metodo"] if indice else None
                        if fontes[fonte] is None:
                            estado = "NAO_APLICA"
                        elif fonte not in listas or (not indice and status == "NAO_AVALIADA"):
                            estado = "NAO_AVALIADO"
                        elif not indice:
                            estado = "AUSENTE"
                        else:
                            estado = "AVALIADO" if indice["metodo"] else "NAO_AVALIADO"
                        linha["estado_" + sufixo] = estado
                    resultados.append(linha)
                continue

            if (
                propriedade in {"comprimento", "precisao", "escala"}
                and valor_a is not None
                and valor_b is not None
            ):
                tipo_a = (campos_a or {}).get("tipo")
                tipo_b = (campos_b or {}).get("tipo")
                if (
                    tipo_a is None
                    or tipo_b is None
                    or not tipo_a.avaliado
                    or not tipo_b.avaliado
                    or tipo_a.valor != tipo_b.valor
                ):
                    continue

            if (
                (valor_a is not None and not valor_a.aplicavel)
                or (valor_b is not None and not valor_b.aplicavel)
            ):
                categoria = "NAO_APLICAVEL"
            elif (
                valor_a is not None
                and valor_b is not None
                and valor_a.avaliado
                and valor_b.avaliado
            ):
                if propriedade in PROPRIEDADES_DOCUMENTACAO:
                    comentario_a = _normalizar_comentario_comparacao(
                        valor_a.valor
                    )
                    comentario_b = _normalizar_comentario_comparacao(
                        valor_b.valor
                    )
                    if comentario_a == comentario_b:
                        if _valores_iguais(valor_a.valor, valor_b.valor):
                            continue
                        categoria = "DIFERENCA_FORMATACAO"
                    else:
                        categoria = "DIFERENCA_DOCUMENTACAO"
                else:
                    if _valores_iguais(valor_a.valor, valor_b.valor):
                        continue
                    categoria = "DIVERGENCIA_ESTRUTURAL"
            else:
                categoria = "NAO_AVALIADA"

            valores_tres_fontes: dict[str, dict[str, Any]] = {}
            for fonte, catalogo in fonte_catalogos.items():
                campos = catalogo.entidades.get(chave)
                if propriedade == "existencia":
                    valores_tres_fontes[fonte] = _render_valor(
                        Valor(campos is not None),
                        True,
                    )
                elif campos is None:
                    valores_tres_fontes[fonte] = _render_valor(None, False)
                else:
                    valores_tres_fontes[fonte] = _render_valor(
                        campos.get(propriedade),
                        True,
                    )
            for fonte in ("baseline", "elaboracao", "postgresql"):
                valores_tres_fontes.setdefault(
                    fonte,
                    {"valor": None, "estado": "NAO_APLICA"},
                )

            resultados.append(
                {
                    "microsservico": pasta,
                    "schema": schema,
                    "categoria_schema": classificar_schema(
                        schema,
                        classificacoes,
                    ),
                    "tabela": tabela,
                    "coluna": (
                        objeto if tipo_objeto == "COLUNA" else None
                    ),
                    "objeto": objeto,
                    "tipo_objeto": tipo_objeto,
                    "propriedade": propriedade,
                    "modalidade": nome_modalidade,
                    "valor_baseline": valores_tres_fontes["baseline"]["valor"],
                    "estado_baseline": valores_tres_fontes["baseline"]["estado"],
                    "valor_em_elaboracao": valores_tres_fontes["elaboracao"]["valor"],
                    "estado_em_elaboracao": valores_tres_fontes["elaboracao"]["estado"],
                    "valor_postgresql": valores_tres_fontes["postgresql"]["valor"],
                    "estado_postgresql": valores_tres_fontes["postgresql"]["estado"],
                    "classificacao": categoria,
                    "motivo": _motivo_categoria(
                        categoria,
                        valor_a,
                        valor_b,
                    ),
                }
            )

    geradas = {(i["schema"], i["tabela"], i["coluna"]): i for i in resultados
               if i["propriedade"] == "geracao" and i["classificacao"] == "DIVERGENCIA_ESTRUTURAL"}
    finais = []
    for i in resultados:
        a, b = [i["valor_" + ("em_elaboracao" if f == "elaboracao" else f)] for f in (fonte_a, fonte_b)]
        if (i["propriedade"] == "default" and i["classificacao"] == "DIVERGENCIA_ESTRUTURAL"
                and "SEQUENCE_DEFAULT" in (a, b) and None in (a, b)
                and (i["schema"], i["tabela"], i["coluna"]) in geradas):
            geracao = geradas[i["schema"], i["tabela"], i["coluna"]]
            geracao["motivo"] = (
                f"Geração por sequência em {ROTULOS[fonte_a if a else fonte_b]}. "
                "A diferença de valor padrão decorre da mesma sequência."
            )
            for fonte, cat in fonte_catalogos.items():
                tabela_fonte = cat.tabelas_por_chave.get((i["schema"], i["tabela"]), {})
                pg = fonte == "postgresql"
                colunas = tabela_fonte.get("colunas" if pg else "atributos", [])
                geracao["default_" + fonte] = next(
                    (c.get("default") for c in colunas if c.get("nome" if pg else "codigo") == i["coluna"]), None)
            continue
        if not i["motivo"]:
            i["motivo"] = _explicar(i, a, b, fonte_a, fonte_b)
        finais.append(i)
    return {**_resumo(finais), "auditoria_metodos_indices": auditoria_indices}, finais


def _explicar(item, a, b, esquerda, direita):
    prop = item["propriedade"]
    ausente = ROTULOS[esquerda if not a else direita]
    if prop == "existencia":
        return f"{'Tabela' if item['tipo_objeto'] == 'TABELA' else 'Coluna'} ausente em {ausente}."
    if prop == "comentario":
        if item["classificacao"] == "DIFERENCA_FORMATACAO":
            if re.findall(r"[\r\n]+", a or "") != re.findall(r"[\r\n]+", b or "") or (
                    re.sub(r"[ \t]+", " ", a or "").strip(" ") != re.sub(r"[ \t]+", " ", b or "").strip(" ")):
                return "Quebras de linha diferentes com o mesmo conteúdo."
            return "Espaços adicionais ou tabulações com o mesmo conteúdo."
        if not (a or "").strip() or not (b or "").strip():
            return f"Comentário ausente em {ROTULOS[esquerda if not (a or '').strip() else direita]}."
        return "Conteúdo dos comentários diferente após normalizar o espaçamento."
    rotulo = {"tipo": "Tipo físico", "comprimento": "Comprimento", "escala": "Escala",
              "precisao": "Precisão", "default": "Valor padrão", "geracao": "Geração automática",
              "modo_geracao": "Modo de identidade", "obrigatoriedade": "Obrigatoriedade"}[prop]
    return f"{rotulo} diferente entre {ROTULOS[esquerda]} e {ROTULOS[direita]}."


def _resumo(resultados):
    total_nao_avaliadas = sum(
        item["classificacao"] == "NAO_AVALIADA"
        for item in resultados
    )
    total_nao_aplicaveis = sum(
        item["classificacao"] == "NAO_APLICAVEL"
        for item in resultados
    )
    classes = {
        classificacao: sum(
            item["classificacao"] == classificacao
            for item in resultados
        )
        for classificacao in (
            "DIVERGENCIA_ESTRUTURAL",
            "DIFERENCA_DOCUMENTACAO",
            "DIFERENCA_FORMATACAO",
        )
    }
    return {
        "status": "APLICAVEL",
        "quantidade_diferencas": sum(classes.values()),
        "quantidade_divergencias_estruturais": classes[
            "DIVERGENCIA_ESTRUTURAL"
        ],
        "quantidade_diferencas_documentais": classes[
            "DIFERENCA_DOCUMENTACAO"
        ],
        "quantidade_diferencas_formatacao": classes[
            "DIFERENCA_FORMATACAO"
        ],
        "quantidade_nao_avaliadas": total_nao_avaliadas,
        "quantidade_nao_aplicaveis": total_nao_aplicaveis,
    }


def _motivo_categoria(
    categoria: str,
    esquerda: Valor | None,
    direita: Valor | None,
) -> str:
    if categoria == "NAO_APLICAVEL":
        motivos = [
            item.motivo
            for item in (esquerda, direita)
            if item is not None and not item.aplicavel and item.motivo
        ]
        return "; ".join(dict.fromkeys(motivos)) or "A propriedade não se aplica."
    if categoria != "NAO_AVALIADA":
        return ""
    motivos = [
        item.motivo if item is not None else "A propriedade não foi extraída."
        for item in (esquerda, direita)
        if item is None or not item.avaliado
    ]
    return "; ".join(dict.fromkeys(motivos)) or "A propriedade não pôde ser comparada."


def comparar_catalogos_detalhados(
    microsservico: str,
    baseline: dict[str, Any] | None,
    elaboracao: dict[str, Any] | None,
    postgresql: dict[str, Any],
    *,
    owners_em_elaboracao: list[str] | None = None,
    classificacoes_schemas: dict[str, Any],
) -> dict[str, Any]:
    owners = owners_em_elaboracao_configurados(owners_em_elaboracao)
    catalogos = {
        "baseline": baseline,
        "elaboracao": elaboracao,
        "postgresql": postgresql,
    }
    normalizados: dict[str, CatalogoNormalizado | None] = {
        nome: (
            _normalizar_catalogo(
                catalogo,
                banco=nome == "postgresql",
                owners_em_elaboracao=owners,
                config=classificacoes_schemas,
            )
            if catalogo is not None
            else None
        )
        for nome, catalogo in catalogos.items()
    }

    modalidades: dict[str, Any] = {}
    diferencas: list[dict[str, Any]] = []
    for nome, (fonte_a, fonte_b, deployment) in MODALIDADES.items():
        resumo, itens = _comparar_modalidade(
            nome,
            fonte_a,
            fonte_b,
            deployment,
            normalizados,
            microsservico,
            classificacoes_schemas,
        )
        modalidades[nome] = resumo
        geracao = {}
        for item in itens:
            if (item["classificacao"] == "DIVERGENCIA_ESTRUTURAL"
                    and item["propriedade"] in {"geracao", "modo_geracao", "default"}):
                chave = (item["schema"], item["tabela"], item["coluna"])
                geracao.setdefault(chave, []).append(item["propriedade"])
        if resumo["status"] == "APLICAVEL":
            resumo["colunas_geracao_default"] = [
                {"schema": s, "tabela": t, "coluna": c, "propriedades": sorted(props)}
                for (s, t, c), props in sorted(geracao.items())
            ]
        diferencas.extend(itens)

    regras = {}
    for f in ("baseline", "elaboracao"):
        cat = normalizados[f]
        if cat:
            for s, t in cat.tabelas_por_chave:
                regra = politica(classificacoes_schemas, s, t, classificar_schema(s, classificacoes_schemas))
                if (s, t) in cat.tabelas_em_elaboracao:
                    regra["perfil"] = "EM_ELABORACAO"
                regras[s, t] = regra
    extras = validar_politicas(catalogos, regras)
    for modo in ("origem_replica", "governanca_geracao"):
        itens = [i for i in extras if i["modalidade"] == modo]
        if modo == "governanca_geracao" or any(r["perfil"] == "REPLICACAO" for r in regras.values()):
            modalidades[modo] = _resumo(itens)
            diferencas.extend(itens)
        else:
            modalidades[modo] = {
                **_resumo([]), "status": "NAO_APLICA",
                "motivo": "Não há tabelas classificadas como replicação neste modelo.",
            }
    for i in diferencas:
        s, t = i["schema"], i["tabela"]
        categoria = classificar_schema(s, classificacoes_schemas)
        i.update(microsservico=microsservico, categoria_schema=categoria,
                 perfil=regras.get((s, t), politica(classificacoes_schemas, s, t, categoria))["perfil"])

    comparacoes_existentes: dict[str, Any] = {}
    for nome, modelo in (("baseline_postgresql", baseline), ("elaboracao_postgresql", elaboracao)):
        if modelo is None:
            comparacoes_existentes[nome] = {"status": "NAO_APLICA"}
            continue
        comparacao = comparar_catalogos(
            modelo,
            postgresql,
            owners_em_elaboracao=owners_em_elaboracao,
        )
        comparacoes_existentes[nome] = {
            "status": "EXECUTADA",
            "divergencias_estruturais": len(comparacao["divergencias"]),
            "avisos_nao_avaliados": len(comparacao["avisos"]),
            "comentarios": len(comparacao["comentarios"]),
            "schemas_modelo": comparacao["schemas_modelo"],
            "schemas_comparados": comparacao["schemas_comparados"],
            "schemas_excluidos": comparacao["schemas_excluidos"],
        }

    schemas_modelo = set()
    for fonte in ("baseline", "elaboracao"):
        normalizado = normalizados[fonte]
        if normalizado is not None:
            schemas_modelo.update(normalizado.schemas)
    schemas = {
        postgresql_schema.get("nome")
        for postgresql_schema in postgresql.get("schemas", [])
    }
    for catalogo in (baseline, elaboracao):
        if catalogo:
            schemas.update(
                item.get("schema")
                for item in catalogo.get("tabelas", [])
                if item.get("schema")
            )
    inventario_elaboracao = (
        normalizados["elaboracao"].inventario_em_elaboracao
        if normalizados["elaboracao"] is not None
        else []
    )
    tabelas_sem_owner = []
    for fonte in ("baseline", "elaboracao"):
        normalizado = normalizados[fonte]
        if normalizado is None:
            continue
        for schema, tabela in sorted(normalizado.tabelas_sem_owner):
            tabelas_sem_owner.append({
                "fonte": fonte,
                "schema": None,
                "tabela": tabela,
                "status": "OWNER_NAO_IDENTIFICADO",
            })

    return {
        "gerado_em": datetime.now().astimezone().isoformat(),
        "microsservico": microsservico,
        "arquivo_baseline": baseline.get("arquivo_origem") if baseline else None,
        "arquivo_em_elaboracao": elaboracao.get("arquivo_origem") if elaboracao else None,
        "banco": postgresql.get("banco"),
        "versao_postgresql": postgresql.get("versao"),
        "somente_leitura": postgresql.get("somente_leitura") is True,
        "schemas": [
            {
                "schema": schema,
                "categoria": classificar_schema(schema, classificacoes_schemas),
                "escopo": (
                    "NO_MODELO"
                    if schema in schemas_modelo
                    else "FORA_DO_MODELO"
                ),
            }
            for schema in sorted(item for item in schemas if isinstance(item, str))
        ],
        "modalidades": modalidades,
        "inventario_em_elaboracao": inventario_elaboracao,
        "tabelas_sem_owner": tabelas_sem_owner,
        "mapa_tabelas": {
            fonte: [
                {"schema": s, "tabela": t}
                for s, t in sorted(cat.tabelas_por_chave)
                if (s, t) not in cat.tabelas_em_elaboracao and s != "<SEM_OWNER>"
            ]
            for fonte, cat in normalizados.items()
            if fonte != "postgresql" and cat is not None
        },
        "comparador_existente": comparacoes_existentes,
        "quantidade_diferencas": sum(
            item["classificacao"]
            in {
                "DIVERGENCIA_ESTRUTURAL",
                "DIFERENCA_DOCUMENTACAO",
                "DIFERENCA_FORMATACAO",
            }
            for item in diferencas
        ),
        "quantidade_nao_avaliadas": sum(
            item["classificacao"] == "NAO_AVALIADA"
            for item in diferencas
        ),
        "quantidade_nao_aplicaveis": sum(
            item["classificacao"] == "NAO_APLICAVEL"
            for item in diferencas
        ),
        "diferencas": diferencas,
    }


def exportar_comparacao_estrutural(
    relatorio: dict[str, Any],
    pasta_relatorios: Path,
) -> tuple[Path, Path]:
    pasta_relatorios.mkdir(parents=True, exist_ok=True)
    identificador = (
        f"{relatorio['microsservico']}_"
        f"{datetime.now():%Y%m%d_%H%M%S_%f}"
    )
    caminho_json = pasta_relatorios / f"comparacao_estrutural_{identificador}.json"
    caminho_csv = pasta_relatorios / f"comparacao_estrutural_{identificador}.csv"
    caminho_json.write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    colunas = [
        "microsservico",
        "schema",
        "categoria_schema",
        "perfil",
        "tabela_origem",
        "campo_origem",
        "valor_origem",
        "valor_replica",
        "default_baseline",
        "default_elaboracao",
        "default_postgresql",
        "tabela",
        "coluna",
        "objeto",
        "tipo_objeto",
        "propriedade",
        "modalidade",
        "valor_baseline",
        "estado_baseline",
        "valor_em_elaboracao",
        "estado_em_elaboracao",
        "valor_postgresql",
        "estado_postgresql",
        "classificacao",
        "motivo",
        "evidencia_indices",
    ]
    with caminho_csv.open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas, extrasaction="ignore")
        escritor.writeheader()
        for diferenca in relatorio["diferencas"]:
            escritor.writerow({
                **diferenca,
                **{
                    chave: json.dumps(valor, ensure_ascii=False, sort_keys=True)
                    if isinstance(valor, (dict, list))
                    else valor
                    for chave, valor in diferenca.items()
                },
            })
    return caminho_json, caminho_csv
