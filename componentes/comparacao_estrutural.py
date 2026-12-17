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
    _normalizar_check,
    _normalizar_expressao,
    _parse_tipo,
    comparar_catalogos,
)
from .escopo import owner_em_elaboracao, owners_em_elaboracao_configurados


EntityKey = tuple[str, str, str, str]
FieldKey = tuple[EntityKey, str]
CATEGORIAS_SCHEMA = {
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
    return {"classificacoes": classificacoes, "padrao": padrao}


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
    if texto and texto.casefold().startswith("nextval("):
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
    if default.startswith("nextval("):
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
    if default.startswith("nextval("):
        return Valor("sequence"), Valor(
            None,
            aplicavel=False,
            motivo="O modo de geração não se aplica a uma sequence.",
        )
    return Valor("nenhuma"), Valor(
        None,
        aplicavel=False,
        motivo="O modo de geração não se aplica a uma coluna sem Identity.",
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
                        "O modo de geração não se aplica sem Identity."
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


def _canonizar_lista(itens: list[Any]) -> list[Any]:
    return sorted(
        itens,
        key=lambda item: json.dumps(
            item,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
    )


def _extrair_checks_pdm(tabela: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    if "checks" not in tabela:
        return [], False
    definicoes = []
    completa = True
    for check in tabela.get("checks", []):
        if not check.get("definicao_disponivel", check.get("definicao") is not None):
            completa = False
            continue
        definicoes.append(
            {
                "escopo": check.get("escopo") or "tabela",
                "colunas": list(check.get("colunas") or []),
                "definicao": _normalizar_check(check.get("definicao")),
            }
        )
    for coluna in tabela.get("atributos", []):
        if "checks" not in coluna:
            completa = False
            continue
        for check in coluna.get("checks", []):
            if not check.get("definicao_disponivel", check.get("definicao") is not None):
                completa = False
                continue
            definicoes.append(
                {
                    "escopo": "coluna",
                    "colunas": [coluna.get("codigo")],
                    "definicao": _normalizar_check(check.get("definicao")),
                }
            )
    return _canonizar_lista(definicoes), completa


def _registrar_constraints_pdm(
    tabela: dict[str, Any],
    chave_tabela: tuple[str, str],
    relacionamentos: list[dict[str, Any]],
    entidades: dict[EntityKey, dict[str, Valor]],
) -> None:
    schema, nome = chave_tabela
    pk_key = (schema, nome, "PRIMARY_KEY", "PRIMARY KEY")
    if "chave_primaria" not in tabela:
        _adicionar(
            entidades,
            pk_key,
            "definicoes",
            None,
            avaliado=False,
            motivo="O leitor do PDM não extraiu a chave primária.",
        )
    else:
        pk = tabela["chave_primaria"]
        situacao = pk.get("situacao")
        if situacao == "identificada" and all(pk.get("atributos") or []):
            definicoes = [list(pk["atributos"])]
            avaliado = True
            motivo = ""
        elif situacao == "nao_declarada":
            definicoes, avaliado, motivo = [], True, ""
        else:
            definicoes, avaliado = None, False
            motivo = "A referência da chave primária não foi resolvida."
        _adicionar(
            entidades,
            pk_key,
            "definicoes",
            definicoes,
            avaliado=avaliado,
            motivo=motivo,
        )

    unique_key = (schema, nome, "UNIQUE", "UNIQUE")
    if "chaves_unicas" not in tabela:
        _adicionar(
            entidades,
            unique_key,
            "definicoes",
            None,
            avaliado=False,
            motivo="O leitor do PDM não extraiu as chaves UNIQUE.",
        )
    else:
        chaves = tabela.get("chaves_unicas", [])
        completa = all(
            item.get("situacao") == "identificada"
            and all(item.get("atributos") or [])
            for item in chaves
        )
        _adicionar(
            entidades,
            unique_key,
            "definicoes",
            _canonizar_lista([list(item["atributos"]) for item in chaves])
            if completa
            else None,
            avaliado=completa,
            motivo="Há chave UNIQUE não resolvida." if not completa else "",
        )

    fk_key = (schema, nome, "FOREIGN_KEY", "FOREIGN KEY")
    fks = [
        item
        for item in relacionamentos
        if item.get("schema_filha") == schema
        and item.get("tabela_filha") == nome
    ]
    fks_completas = all(
        item.get("situacao") == "identificado"
        and item.get("schema_pai")
        and item.get("tabela_pai")
        and item.get("schema_filha")
        and item.get("tabela_filha")
        and item.get("atributos")
        and all(
            join.get("atributo_pai") and join.get("atributo_filha")
            for join in item.get("atributos", [])
        )
        for item in fks
    )
    definicoes_fk = [
        {
            "schema_origem": item.get("schema_filha"),
            "tabela_origem": item.get("tabela_filha"),
            "colunas_origem": [
                join.get("atributo_filha") for join in item.get("atributos", [])
            ],
            "schema_destino": item.get("schema_pai"),
            "tabela_destino": item.get("tabela_pai"),
            "colunas_destino": [
                join.get("atributo_pai") for join in item.get("atributos", [])
            ],
        }
        for item in fks
    ]
    _adicionar(
        entidades,
        fk_key,
        "definicoes",
        _canonizar_lista(definicoes_fk) if fks_completas else None,
        avaliado=fks_completas,
        motivo="Há relacionamento FK não resolvido."
        if not fks_completas
        else "",
    )

    check_key = (schema, nome, "CHECK", "CHECK")
    checks, checks_completos = _extrair_checks_pdm(tabela)
    _adicionar(
        entidades,
        check_key,
        "definicoes",
        checks if checks_completos else None,
        avaliado=checks_completos,
        motivo="O leitor do PDM não extraiu todas as definições CHECK."
        if not checks_completos
        else "",
    )

    index_key = (schema, nome, "INDEX", "INDEX")
    if "indices" not in tabela:
        _adicionar(
            entidades,
            index_key,
            "definicoes",
            None,
            avaliado=False,
            motivo="O leitor do PDM não extraiu o inventário de índices.",
        )
        _adicionar(
            entidades,
            index_key,
            "metodos",
            None,
            avaliado=False,
            motivo="O método do índice não foi extraído do PDM.",
        )
    else:
        indices = tabela.get("indices", [])
        chaves_de_constraints = {
            tuple(tabela.get("chave_primaria", {}).get("atributos") or [])
        }
        chaves_de_constraints.update(
            tuple(item.get("atributos") or [])
            for item in tabela.get("chaves_unicas", [])
            if item.get("situacao") == "identificada"
        )
        indices = [
            item
            for item in indices
            if not (
                item.get("unico")
                and tuple(item.get("colunas") or []) in chaves_de_constraints
            )
        ]
        completos = all(
            item.get("definicao_disponivel")
            and item.get("unico") is not None
            for item in indices
        )
        definicoes = []
        for item in indices:
            opcoes = str(item.get("opcoes_fisicas") or "")
            match = re.search(r"\bwhere\b(.+)$", opcoes, re.IGNORECASE | re.DOTALL)
            colunas_indice = [
                {
                    "nome": coluna,
                    "expressao": None,
                    "chave": True,
                }
                for coluna in item.get("colunas", [])
            ]
            definicoes.append(
                {
                    "colunas": colunas_indice,
                    "unico": item.get("unico"),
                    "predicado": _normalizar_check(match.group(1)) if match else None,
                }
            )
        _adicionar(
            entidades,
            index_key,
            "definicoes",
            _canonizar_lista(definicoes) if completos else None,
            avaliado=completos,
            motivo="A definição de um índice não foi totalmente extraída."
            if not completos
            else "",
        )
        if indices:
            _adicionar(
                entidades,
                index_key,
                "metodos",
                None,
                avaliado=False,
                motivo="O método do índice não foi extraído do PDM.",
            )
        else:
            _adicionar(
                entidades,
                index_key,
                "metodos",
                None,
                aplicavel=False,
                motivo="A tabela não tem índices definidos no PDM.",
            )


def _normalizar_catalogo(
    catalogo: dict[str, Any],
    *,
    banco: bool,
    owners_em_elaboracao: set[str],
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

                _registrar_constraints_banco(
                    schema,
                    nome,
                    tabela,
                    entidades,
                )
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

        _registrar_constraints_pdm(
            tabela,
            chave_tabela,
            relacionamentos,
            entidades,
        )

    return CatalogoNormalizado(
        entidades,
        schemas,
        tabelas_em_elaboracao,
        tabelas_sem_owner,
        inventario_em_elaboracao,
        tabelas_por_chave,
    )


def _registrar_constraints_banco(
    schema: str,
    nome: str,
    tabela: dict[str, Any],
    entidades: dict[EntityKey, dict[str, Valor]],
) -> None:
    constraints = tabela.get("constraints")
    if not isinstance(constraints, list):
        constraints = []
        constraints_avaliadas = False
    else:
        constraints_avaliadas = True
    indices = tabela.get("indices")
    if not isinstance(indices, list):
        indices = []
        indices_avaliados = False
    else:
        indices_avaliados = True

    colecoes = (
        ("PRIMARY_KEY", "PRIMARY KEY", "PRIMARY KEY"),
        ("UNIQUE", "UNIQUE", "UNIQUE"),
        ("FOREIGN_KEY", "FOREIGN KEY", "FOREIGN KEY"),
        ("CHECK", "CHECK", "CHECK"),
    )
    for kind, label, db_kind in colecoes:
        key = (schema, nome, kind, label)
        if not constraints_avaliadas:
            _adicionar(
                entidades,
                key,
                "definicoes",
                None,
                avaliado=False,
                motivo="O PostgreSQL não retornou o inventário de constraints.",
            )
            continue
        itens = [item for item in constraints if item.get("tipo") == db_kind]
        if kind == "PRIMARY_KEY":
            definicoes = [
                list(item.get("colunas") or [])
                for item in itens
                if item.get("colunas")
            ]
            completa = len(definicoes) == len(itens)
        elif kind == "UNIQUE":
            definicoes = [
                list(item.get("colunas") or [])
                for item in itens
                if item.get("colunas")
            ]
            completa = len(definicoes) == len(itens)
        elif kind == "FOREIGN_KEY":
            definicoes = [
                {
                    "schema_origem": schema,
                    "tabela_origem": nome,
                    "colunas_origem": list(item.get("colunas") or []),
                    "schema_destino": item.get("schema_referenciado"),
                    "tabela_destino": item.get("tabela_referenciada"),
                    "colunas_destino": list(item.get("colunas_referenciadas") or []),
                }
                for item in itens
            ]
            completa = all(
                item["colunas_origem"]
                and item["schema_destino"]
                and item["tabela_destino"]
                and item["colunas_destino"]
                for item in definicoes
            )
        else:
            definicoes = [
                {
                    "colunas": list(item.get("colunas") or []),
                    "definicao": _normalizar_check(item.get("definicao")),
                }
                for item in itens
            ]
            completa = all(item["definicao"] for item in definicoes)
        _adicionar(
            entidades,
            key,
            "definicoes",
            _canonizar_lista(definicoes) if completa else None,
            avaliado=completa,
            motivo=f"Alguma definição {label} do PostgreSQL está incompleta."
            if not completa
            else "",
        )

    index_key = (schema, nome, "INDEX", "INDEX")
    if not indices_avaliados:
        _adicionar(
            entidades,
            index_key,
            "definicoes",
            None,
            avaliado=False,
            motivo="O PostgreSQL não retornou o inventário de índices.",
        )
        _adicionar(
            entidades,
            index_key,
            "metodos",
            None,
            avaliado=False,
            motivo="O PostgreSQL não retornou os métodos dos índices.",
        )
    else:
        indices_validos = [
            item for item in indices if not item.get("criado_por_constraint")
        ]
        completas = True
        definicoes: list[dict[str, Any]] = []
        metodos: list[str] = []
        for indice in indices_validos:
            colunas = indice.get("colunas")
            if not colunas:
                completas = False
                continue
            if any(not coluna.get("nome") for coluna in colunas):
                completas = False
                continue
            definicoes.append(
                {
                    "colunas": [
                        {
                            "nome": coluna.get("nome"),
                            "expressao": (
                                None
                                if coluna.get("expressao") == coluna.get("nome")
                                else coluna.get("expressao")
                            ),
                            "chave": coluna.get("chave", True),
                        }
                        for coluna in colunas
                        if coluna.get("chave", True)
                    ],
                    "unico": indice.get("unico"),
                    "predicado": _normalizar_check(indice.get("predicado")),
                }
            )
            metodos.append(indice.get("metodo"))
        _adicionar(
            entidades,
            index_key,
            "definicoes",
            _canonizar_lista(definicoes) if completas else None,
            avaliado=completas,
            motivo="Há índice do PostgreSQL sem definição comparável."
            if not completas
            else "",
        )
        if indices_validos:
            _adicionar(
                entidades,
                index_key,
                "metodos",
                _canonizar_lista(metodos),
                avaliado=all(isinstance(item, str) and item for item in metodos),
                motivo="O método de algum índice não foi extraído."
                if any(not isinstance(item, str) or not item for item in metodos)
                else "",
            )
        else:
            _adicionar(
                entidades,
                index_key,
                "metodos",
                None,
                aplicavel=False,
                motivo="A tabela não tem índices comparáveis no PostgreSQL.",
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
        }, []

    chaves = set(catalogo_a.entidades) | set(catalogo_b.entidades)
    resultados: list[dict[str, Any]] = []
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
    }, resultados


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
        diferencas.extend(itens)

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
