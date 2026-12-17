"""Compara catálogos PowerDesigner e PostgreSQL sem inferir metadados ausentes."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from .escopo import (
    dados_owner,
    owner_em_elaboracao,
    owners_em_elaboracao_configurados,
)


SCHEMA_EM_ELABORACAO = "em_elaboracao"

_ALIASES = {
    "int2": "smallint",
    "smallserial": "smallint",
    "serial2": "smallint",
    "int4": "integer",
    "int": "integer",
    "serial": "integer",
    "serial4": "integer",
    "int8": "bigint",
    "bigserial": "bigint",
    "serial8": "bigint",
    "bool": "boolean",
    "character varying": "varchar",
    "character": "char",
    "bpchar": "char",
    "decimal": "numeric",
    "double precision": "float8",
    "real": "float4",
    "float": "float8",
    "timestamp": "timestamp",
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "time without time zone": "time",
    "time with time zone": "timetz",
}

_LENGTH_TYPES = {"varchar", "char", "bit", "varbit"}
_NUMERIC_TYPES = {"numeric"}
_TEMPORAL_TYPES = {"time", "timetz", "timestamp", "timestamptz"}
_INTEGER_TYPES = {"smallint", "integer", "bigint"}


def _normalizar_identificador(valor: Any) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def _dimensoes_numeric_pdm(
    tipo: str,
    objeto: dict[str, Any],
) -> tuple[int | None, int | None, bool, str]:
    especificacao = re.fullmatch(
        r"\s*(?:numeric|decimal)\s*"
        r"(?:\(\s*(\d+)\s*(?:,\s*(-?\d+)\s*)?\))?"
        r"(?:\[\])*\s*",
        tipo,
        re.IGNORECASE,
    )
    if especificacao is None:
        return None, None, False, "DataType NUMERIC/DECIMAL não reconhecido."

    comprimento = objeto.get("comprimento")
    precisao_pdm = objeto.get("precisao")
    escala_pdm = objeto.get("escala")
    if especificacao.group(1) is not None:
        precisao = int(especificacao.group(1))
        escala = int(especificacao.group(2) or 0)
        metadados = (
            (comprimento, precisao),
            (precisao_pdm, escala),
            (escala_pdm, escala),
        )
        if any(
            valor is not None and valor != esperado
            for valor, esperado in metadados
        ):
            return (
                None,
                None,
                False,
                "DataType NUMERIC/DECIMAL diverge de Length/Precision/Scale.",
            )
        return precisao, escala, True, ""

    if comprimento is None:
        if precisao_pdm not in (None, 0) or escala_pdm not in (None, 0):
            return (
                None,
                None,
                False,
                "A escala NUMERIC/DECIMAL foi extraída sem precisão total.",
            )
        return None, None, True, ""

    escala = escala_pdm if escala_pdm is not None else precisao_pdm
    return int(comprimento), int(escala or 0), True, ""


def _parse_tipo(
    tipo: Any,
    objeto: dict[str, Any],
    *,
    origem_pdm: bool = False,
) -> dict[str, Any]:
    if not isinstance(tipo, str) or not tipo.strip():
        return {
            "familia": None,
            "comprimento": None,
            "precisao": None,
            "escala": None,
        }

    valor = tipo.strip().lower().replace("pg_catalog.", "")
    arrays = ""
    while valor.endswith("]") and "[" in valor:
        inicio = valor.rfind("[")
        arrays = "[]" + arrays
        valor = valor[:inicio].strip()

    args: list[int] = []
    temporal = re.match(
        r"^(time|timestamp)\s*\(\s*(\d+)\s*\)\s*(with(?:out)? time zone)?$",
        valor,
    )
    if temporal:
        base = temporal.group(1)
        if temporal.group(3) == "with time zone":
            base += " with time zone"
        elif temporal.group(3) == "without time zone":
            base += " without time zone"
        args = [int(temporal.group(2))]
    else:
        especificacao = re.fullmatch(r"(.+?)\s*\(([^()]*)\)", valor)
        if especificacao:
            valor = especificacao.group(1).strip()
            try:
                args = [int(parte.strip()) for parte in especificacao.group(2).split(",")]
            except ValueError:
                args = []
        base = valor

    familia = _ALIASES.get(base, base)
    if base == "float" and args:
        familia = "float4" if args[0] <= 24 else "float8"
    familia += arrays

    if origem_pdm and familia.rstrip("[]") == "numeric":
        precisao, escala, dimensoes_avaliadas, motivo = _dimensoes_numeric_pdm(
            str(tipo),
            objeto,
        )
        return {
            "familia": familia,
            "comprimento": None,
            "precisao": precisao,
            "escala": escala,
            "dimensoes_avaliadas": dimensoes_avaliadas,
            "motivo_dimensoes": motivo,
        }

    comprimento = objeto.get("comprimento")
    precisao = objeto.get("precisao")
    escala = objeto.get("escala")
    if familia.rstrip("[]") in _LENGTH_TYPES and comprimento is None and args:
        comprimento = args[0]
    if familia.rstrip("[]") in _NUMERIC_TYPES:
        if precisao is None and args:
            precisao = args[0]
        if escala is None and len(args) > 1:
            escala = args[1]
    if familia.rstrip("[]") in _TEMPORAL_TYPES and precisao is None and args:
        precisao = args[0]

    return {
        "familia": familia,
        "comprimento": comprimento,
        "precisao": precisao,
        "escala": escala,
    }


def _valor_serial_equivalente(
    modelo: dict[str, Any],
    banco: dict[str, Any],
) -> bool:
    tipo_modelo = str(modelo.get("tipo", "")).strip().lower()
    if tipo_modelo not in {"serial", "serial2", "serial4", "serial8", "smallserial", "bigserial"}:
        return False
    if banco.get("identity") in {"a", "d"}:
        return False
    valor_default = str(banco.get("default") or "").lower()
    return valor_default.startswith("nextval(")


def _normalizar_expressao(valor: Any) -> str | None:
    if not isinstance(valor, str) or not valor.strip():
        return None
    return re.sub(r"\s+", " ", valor.strip()).rstrip(";")


def _normalizar_check(
    valor: Any,
    colunas_data: set[str] | None = None,
) -> str | None:
    expressao = _normalizar_expressao(valor)
    if expressao is None:
        return None
    expressao = re.sub(r"^check\s*", "", expressao, flags=re.IGNORECASE)
    while expressao.startswith("(") and expressao.endswith(")"):
        nivel = 0
        envolve_tudo = True
        for indice, caractere in enumerate(expressao):
            if caractere == "(":
                nivel += 1
            elif caractere == ")":
                nivel -= 1
                if nivel == 0 and indice < len(expressao) - 1:
                    envolve_tudo = False
                    break
        if not envolve_tudo or nivel != 0:
            break
        expressao = expressao[1:-1].strip()
    expressao = re.sub(r"\s+", " ", expressao)
    try:
        from pglast.parser import ParseError, parse_sql_json
    except ImportError:
        return expressao
    try:
        statements = json.loads(parse_sql_json(f"SELECT ({expressao})"))["stmts"]
        if len(statements) == 1:
            no = statements[0]["stmt"]["SelectStmt"]["targetList"][0]["ResTarget"]["val"]
            return json.dumps(
                _normalizar_ast_sql(no, colunas_data),
                ensure_ascii=False,
                sort_keys=True,
            )
    except (ParseError, KeyError, IndexError, TypeError, json.JSONDecodeError):
        pass
    return expressao


def _normalizar_ast_sql(
    no: Any,
    colunas_data: set[str] | None = None,
) -> Any:
    if isinstance(no, list):
        return tuple(_normalizar_ast_sql(item, colunas_data) for item in no)
    if not isinstance(no, dict):
        return no

    if "FuncCall" in no and colunas_data:
        chamada = no["FuncCall"]
        funcao = [
            item.get("String", {}).get("sval", "").casefold()
            for item in chamada.get("funcname", [])
        ]
        argumentos = chamada.get("args", [])
        if funcao and funcao[-1] == "to_char" and argumentos:
            primeiro = argumentos[0]
            if isinstance(primeiro, dict) and "TypeCast" in primeiro:
                cast = primeiro["TypeCast"]
                nomes_tipo = [
                    item.get("String", {}).get("sval", "").casefold()
                    for item in cast.get("typeName", {}).get("names", [])
                ]
                coluna = cast.get("arg", {}).get("ColumnRef", {})
                campos = coluna.get("fields", [])
                nome_coluna = (
                    campos[-1].get("String", {}).get("sval", "").casefold()
                    if campos
                    else ""
                )
                if nomes_tipo and nomes_tipo[-1] == "timestamptz" and nome_coluna in colunas_data:
                    chamada = {
                        **chamada,
                        "args": [cast["arg"], *argumentos[1:]],
                    }
                    no = {"FuncCall": chamada}

    if "BoolExpr" in no:
        expressao = no["BoolExpr"]
        operador = expressao.get("boolop")
        argumentos = [
            _normalizar_ast_sql(item, colunas_data)
            for item in expressao.get("args", [])
        ]
        if operador in {"AND_EXPR", "OR_EXPR"}:
            achatados = []
            for argumento in argumentos:
                if (
                    isinstance(argumento, tuple)
                    and len(argumento) == 2
                    and argumento[0] == operador
                ):
                    achatados.extend(argumento[1])
                else:
                    achatados.append(argumento)
            argumentos = sorted(achatados, key=repr)
        return operador, tuple(argumentos)

    if "A_Expr" in no:
        expressao = no["A_Expr"]
        kind = expressao.get("kind")
        operadores = tuple(
            item.get("String", {}).get("sval")
            for item in expressao.get("name", [])
        )
        esquerda = _normalizar_ast_sql(expressao.get("lexpr"), colunas_data)
        direita = expressao.get("rexpr")
        if kind == "AEXPR_IN" and operadores == ("=",):
            itens = direita.get("List", {}).get("items", [])
            return "ANY", esquerda, tuple(
                _normalizar_ast_sql(item, colunas_data) for item in itens
            )
        if kind == "AEXPR_OP_ANY" and operadores == ("=",):
            expressao_array = direita
            while isinstance(expressao_array, dict) and "TypeCast" in expressao_array:
                expressao_array = expressao_array["TypeCast"].get("arg")
            itens = (
                expressao_array.get("A_ArrayExpr", {}).get("elements", [])
                if isinstance(expressao_array, dict)
                else []
            )
            return "ANY", esquerda, tuple(
                _normalizar_ast_sql(item, colunas_data) for item in itens
            )
        if kind in {"AEXPR_BETWEEN", "AEXPR_NOT_BETWEEN"}:
            limites = direita.get("List", {}).get("items", [])
            if len(limites) == 2:
                if kind == "AEXPR_BETWEEN":
                    operadores_limite = ((">=", limites[0]), ("<=", limites[1]))
                    bool_operator = "AND_EXPR"
                else:
                    operadores_limite = (("<", limites[0]), (">", limites[1]))
                    bool_operator = "OR_EXPR"
                argumentos = tuple(
                    _normalizar_ast_sql(
                        {
                            "A_Expr": {
                                "kind": "AEXPR_OP",
                                "name": [{"String": {"sval": operador}}],
                                "lexpr": expressao.get("lexpr"),
                                "rexpr": limite,
                            }
                        },
                        colunas_data,
                    )
                    for operador, limite in operadores_limite
                )
                return bool_operator, tuple(sorted(argumentos, key=repr))

    if "TypeCast" in no:
        cast = no["TypeCast"]
        nomes = [
            item.get("String", {}).get("sval", "").casefold()
            for item in cast.get("typeName", {}).get("names", [])
        ]
        if (
            nomes
            and nomes[-1] in {"text", "varchar", "bpchar"}
            and cast.get("typeName", {}).get("typemod", -1) == -1
        ):
            return _normalizar_ast_sql(cast.get("arg"), colunas_data)

    return tuple(
        (chave, _normalizar_ast_sql(valor, colunas_data))
        for chave, valor in sorted(no.items())
        if chave not in {
            "location", "stmt_location", "stmt_len",
            "list_start", "list_end", "rexpr_list_start", "rexpr_list_end",
        }
    )


def _schema_por_nome(catalogo_banco: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        _normalizar_identificador(schema.get("nome")): schema
        for schema in catalogo_banco.get("schemas", [])
        if _normalizar_identificador(schema.get("nome"))
    }


def _adicionar_divergencia(
    divergencias: list[dict[str, Any]],
    categoria: str,
    schema: str,
    tabela: str,
    propriedade: str,
    valor_modelo: Any,
    valor_banco: Any,
    *,
    coluna: str = "",
    gravidade: str = "ERRO",
    mensagem: str = "",
) -> None:
    divergencias.append(
        {
            "categoria": categoria,
            "gravidade": gravidade,
            "schema": schema,
            "tabela": tabela,
            "coluna": coluna,
            "propriedade": propriedade,
            "modelo": valor_modelo,
            "banco": valor_banco,
            "mensagem": mensagem,
            "confirmada": gravidade == "ERRO",
            "cobrar_implantacao": True,
        }
    )


def _avisar_nao_comparado(
    avisos: list[dict[str, Any]],
    schema: str,
    tabela: str,
    objeto: str,
    propriedade: str,
    mensagem: str,
) -> None:
    avisos.append(
        {
            "categoria": "METADADO_NAO_COMPARADO",
            "gravidade": "REQUER_ANALISE",
            "schema": schema,
            "tabela": tabela,
            "objeto": objeto,
            "propriedade": propriedade,
            "mensagem": mensagem,
        }
    )


def _classificar_comentario(modelo: Any, banco: Any) -> str:
    modelo_texto = modelo if isinstance(modelo, str) else ""
    banco_texto = banco if isinstance(banco, str) else ""
    modelo_presente = bool(modelo_texto.strip())
    banco_presente = bool(banco_texto.strip())
    if not modelo_presente and not banco_presente:
        return "AUSENTE_EM_AMBOS"
    if not modelo_presente:
        return "AUSENTE_NO_MODELO"
    if not banco_presente:
        return "AUSENTE_NO_BANCO"
    if modelo_texto == banco_texto:
        return "CONFORME"
    if " ".join(modelo_texto.split()) == " ".join(banco_texto.split()):
        return "DIFERENCA_SO_ESPACOS_QUEBRAS"
    return "DIVERGENTE"


def _registrar_comentario(
    comentarios: list[dict[str, Any]],
    schema: str,
    tabela: str,
    objeto: str,
    modelo: Any,
    banco: Any,
) -> None:
    comentarios.append(
        {
            "schema": schema,
            "tabela": tabela,
            "objeto": objeto,
            "modelo": modelo if isinstance(modelo, str) else "",
            "banco": banco if isinstance(banco, str) else "",
            "classificacao": _classificar_comentario(modelo, banco),
        }
    )


def _colunas_por_nome(itens: list[dict[str, Any]], chave: str) -> dict[str, dict[str, Any]]:
    return {
        _normalizar_identificador(item.get(chave)): item
        for item in itens
        if _normalizar_identificador(item.get(chave))
    }


def _comparar_propriedade(
    divergencias: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    schema: str,
    tabela: str,
    propriedade: str,
    modelo: Any,
    banco: Any,
    *,
    coluna: str = "",
) -> None:
    if modelo is None and banco is None:
        return
    if modelo is None or banco is None:
        _avisar_nao_comparado(
            avisos,
            schema,
            tabela,
            coluna or tabela,
            propriedade,
            "A propriedade não foi extraída dos dois lados; não é classificada como divergência.",
        )
        return
    if modelo != banco:
        _adicionar_divergencia(
            divergencias,
            "PROPRIEDADE_DIVERGENTE",
            schema,
            tabela,
            propriedade,
            modelo,
            banco,
            coluna=coluna,
        )


def _comparar_colunas(
    schema: str,
    modelo_tabela: dict[str, Any],
    tabela_banco: dict[str, Any],
    divergencias: list[dict[str, Any]],
    inventario: list[dict[str, Any]],
    comentarios: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    sugestoes: list[dict[str, Any]],
) -> None:
    nome_tabela = modelo_tabela["codigo"]
    colunas_modelo = _colunas_por_nome(modelo_tabela.get("atributos", []), "codigo")
    colunas_banco = _colunas_por_nome(tabela_banco.get("colunas", []), "nome")
    for nome in sorted(colunas_modelo.keys() | colunas_banco.keys()):
        coluna_modelo = colunas_modelo.get(nome)
        coluna_banco = colunas_banco.get(nome)
        status = (
            "NOS_DOIS"
            if coluna_modelo and coluna_banco
            else "SOMENTE_PDM"
            if coluna_modelo
            else "SOMENTE_BANCO"
        )
        inventario.append(
            {
                "tipo": "COLUNA",
                "schema": schema,
                "tabela": nome_tabela,
                "objeto": nome,
                "status": status,
            }
        )
        if coluna_modelo is None:
            _adicionar_divergencia(
                divergencias,
                "COLUNA_SOMENTE_NO_BANCO",
                schema,
                nome_tabela,
                "existencia",
                None,
                nome,
                coluna=nome,
            )
            continue
        if coluna_banco is None:
            _adicionar_divergencia(
                divergencias,
                "COLUNA_SOMENTE_NO_PDM",
                schema,
                nome_tabela,
                "existencia",
                nome,
                None,
                coluna=nome,
            )
            continue

        spec_modelo = _parse_tipo(
            coluna_modelo.get("tipo"),
            coluna_modelo,
            origem_pdm=True,
        )
        spec_banco = _parse_tipo(coluna_banco.get("tipo"), coluna_banco)
        tipo_modelo = spec_modelo["familia"]
        tipo_banco = spec_banco["familia"]
        if tipo_modelo is None or tipo_banco is None:
            _avisar_nao_comparado(
                avisos,
                schema,
                nome_tabela,
                nome,
                "tipo",
                "Tipo não extraído em um dos catálogos.",
            )
        elif tipo_modelo != tipo_banco:
            categoria_tipo = (
                "TIPO_CAPACIDADE_DIVERGENTE"
                if tipo_modelo.rstrip("[]") in _INTEGER_TYPES
                and tipo_banco.rstrip("[]") in _INTEGER_TYPES
                else "TIPO_DIVERGENTE"
            )
            _adicionar_divergencia(
                divergencias,
                categoria_tipo,
                schema,
                nome_tabela,
                "tipo",
                coluna_modelo.get("tipo"),
                coluna_banco.get("tipo"),
                coluna=nome,
            )

        familia = (tipo_modelo or tipo_banco or "").rstrip("[]")
        if familia in _LENGTH_TYPES:
            _comparar_propriedade(
                divergencias,
                avisos,
                schema,
                nome_tabela,
                "comprimento",
                spec_modelo["comprimento"],
                spec_banco["comprimento"],
                coluna=nome,
            )
        if familia in _NUMERIC_TYPES:
            if not spec_modelo.get("dimensoes_avaliadas", True):
                for propriedade in ("precisao", "escala"):
                    _avisar_nao_comparado(
                        avisos,
                        schema,
                        nome_tabela,
                        nome,
                        propriedade,
                        spec_modelo.get("motivo_dimensoes")
                        or "Dimensões NUMERIC/DECIMAL não avaliadas.",
                    )
            else:
                _comparar_propriedade(
                    divergencias,
                    avisos,
                    schema,
                    nome_tabela,
                    "precisao",
                    spec_modelo["precisao"],
                    spec_banco["precisao"],
                    coluna=nome,
                )
                _comparar_propriedade(
                    divergencias,
                    avisos,
                    schema,
                    nome_tabela,
                    "escala",
                    spec_modelo["escala"],
                    spec_banco["escala"],
                    coluna=nome,
                )
        if familia in _TEMPORAL_TYPES:
            _comparar_propriedade(
                divergencias,
                avisos,
                schema,
                nome_tabela,
                "precisao",
                spec_modelo["precisao"],
                spec_banco["precisao"],
                coluna=nome,
            )

        obrigatorio_modelo = coluna_modelo.get("obrigatorio")
        obrigatorio_banco = coluna_banco.get("obrigatorio")
        if obrigatorio_modelo is None:
            _avisar_nao_comparado(
                avisos,
                schema,
                nome_tabela,
                nome,
                "obrigatoriedade",
                "A propriedade Column.Mandatory não está disponível no PDM.",
            )
        elif obrigatorio_banco is None:
            _avisar_nao_comparado(
                avisos,
                schema,
                nome_tabela,
                nome,
                "obrigatoriedade",
                "A nulabilidade não está disponível no catálogo PostgreSQL.",
            )
        elif bool(obrigatorio_modelo) != bool(obrigatorio_banco):
            _adicionar_divergencia(
                divergencias,
                "OBRIGATORIEDADE_DIVERGENTE",
                schema,
                nome_tabela,
                "obrigatorio",
                obrigatorio_modelo,
                obrigatorio_banco,
                coluna=nome,
            )

        if "default" not in coluna_modelo or "default" not in coluna_banco:
            _avisar_nao_comparado(
                avisos,
                schema,
                nome_tabela,
                nome,
                "default",
                "O default não foi extraído de um dos catálogos.",
            )
        elif _valor_serial_equivalente(coluna_modelo, coluna_banco):
            pass
        elif _normalizar_expressao(coluna_modelo["default"]) != _normalizar_expressao(coluna_banco["default"]):
            _adicionar_divergencia(
                divergencias,
                "DEFAULT_DIVERGENTE",
                schema,
                nome_tabela,
                "default",
                coluna_modelo["default"],
                coluna_banco["default"],
                coluna=nome,
            )

        if "comentario" in coluna_modelo and "comentario" in coluna_banco:
            _registrar_comentario(
                comentarios,
                schema,
                nome_tabela,
                nome,
                coluna_modelo["comentario"],
                coluna_banco["comentario"],
            )
        else:
            _avisar_nao_comparado(
                avisos, schema, nome_tabela, nome, "comentario",
                "O comentário não foi extraído de um dos catálogos.",
            )

    _sugerir_renomeacoes_colunas(
        schema,
        nome_tabela,
        colunas_modelo,
        colunas_banco,
        sugestoes,
    )


def _check_signature(
    expressao: Any,
    colunas_data: set[str] | None = None,
) -> str | None:
    return _normalizar_check(expressao, colunas_data)


def _signature_constraint(
    item: dict[str, Any],
    kind: str,
    colunas_data: set[str] | None = None,
) -> tuple[Any, ...] | None:
    cols = tuple(item.get("atributos") or item.get("colunas") or [])
    if kind == "PRIMARY KEY":
        return (cols,) if cols and all(cols) else None
    if kind == "UNIQUE":
        return (cols,) if cols and all(cols) else None
    if kind == "FOREIGN KEY":
        return (
            cols,
            item.get("schema_pai") or item.get("schema_referenciado"),
            item.get("tabela_pai") or item.get("tabela_referenciada"),
            tuple(item.get("atributos_pai") or item.get("colunas_referenciadas") or []),
        )
    if kind == "CHECK":
        return (_check_signature(item.get("definicao"), colunas_data),)
    return None


def _comparar_conjunto_constraints(
    schema: str,
    tabela: str,
    kind: str,
    model_items: list[dict[str, Any]],
    db_items: list[dict[str, Any]],
    divergencias: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    comparacao_incompleta: bool = False,
    colunas_data: set[str] | None = None,
) -> None:
    prepared_model: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    prepared_db: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    incompleta = comparacao_incompleta
    for item in model_items:
        if (
            kind == "CHECK"
            and not item.get("definicao_disponivel", True)
        ) or (
            kind == "UNIQUE"
            and item.get("situacao") == "referencia_nao_resolvida"
        ):
            incompleta = True
            _avisar_nao_comparado(
                avisos,
                schema,
                tabela,
                item.get("nome", kind),
                kind,
                "A definição da constraint não foi extraída completamente do PDM.",
            )
            continue
        assinatura = _signature_constraint(item, kind, colunas_data)
        if assinatura is None or (kind == "CHECK" and assinatura[-1] is None):
            incompleta = True
            _avisar_nao_comparado(
                avisos,
                schema,
                tabela,
                item.get("nome", kind),
                kind,
                "A definição da constraint não é suficiente para uma comparação segura.",
            )
            continue
        prepared_model[assinatura].append(item)
    for item in db_items:
        assinatura = _signature_constraint(item, kind, colunas_data)
        if assinatura is not None and (kind != "CHECK" or assinatura[-1] is not None):
            prepared_db[assinatura].append(item)

    for assinatura in prepared_model.keys() | prepared_db.keys():
        modelos = prepared_model.get(assinatura, [])
        bancos = prepared_db.get(assinatura, [])
        comuns = min(len(modelos), len(bancos))
        for modelo, banco in zip(modelos[:comuns], bancos[:comuns]):
            nome_modelo = modelo.get("constraint_pk") or modelo.get("constraint_fk") or modelo.get("nome")
            nome_banco = banco.get("nome")
            if nome_modelo and nome_banco and nome_modelo != nome_banco:
                _adicionar_divergencia(
                    divergencias,
                    "NOME_CONSTRAINT_DIVERGENTE",
                    schema,
                    tabela,
                    f"nome_{kind}",
                    nome_modelo,
                    nome_banco,
                    gravidade="NOTIFICACAO",
                )
        for item in modelos[comuns:]:
            _adicionar_divergencia(
                divergencias,
                f"{kind.replace(' ', '_')}_SOMENTE_NO_PDM",
                schema,
                tabela,
                "definicao",
                item,
                None,
            )
        for item in bancos[comuns:]:
            if incompleta:
                _avisar_nao_comparado(
                    avisos,
                    schema,
                    tabela,
                    item.get("nome", kind),
                    kind,
                    "Há constraints do PDM sem definição; não é seguro afirmar que esta constraint existe somente no banco.",
                )
                continue
            _adicionar_divergencia(
                divergencias,
                f"{kind.replace(' ', '_')}_SOMENTE_NO_BANCO",
                schema,
                tabela,
                "definicao",
                None,
                item,
            )


def _fks_modelo_por_tabela(
    catalogo_modelo: dict[str, Any],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    resultado: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rel in catalogo_modelo.get("relacionamentos", []):
        chave = (
            _normalizar_identificador(rel.get("schema_filha")),
            _normalizar_identificador(rel.get("tabela_filha")),
        )
        if all(chave):
            resultado[chave].append(
                {
                    "constraint_fk": rel.get("constraint_fk") or rel.get("codigo"),
                    "atributos": [join.get("atributo_filha") for join in rel.get("atributos", [])],
                    "atributos_pai": [join.get("atributo_pai") for join in rel.get("atributos", [])],
                    "schema_pai": rel.get("schema_pai"),
                    "tabela_pai": rel.get("tabela_pai"),
                    "situacao": rel.get("situacao"),
                }
            )
    return resultado


def _comparar_chaves_e_indices(
    schema: str,
    modelo_tabela: dict[str, Any],
    banco_tabela: dict[str, Any],
    fks_modelo: list[dict[str, Any]],
    divergencias: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    relacionamentos_extraidos: bool,
) -> None:
    tabela = modelo_tabela["codigo"]
    constraints_banco = banco_tabela.get("constraints", [])
    if "chave_primaria" not in modelo_tabela:
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "PRIMARY KEY",
            "O leitor do PDM não extraiu a chave primária.",
        )
        pk_modelo: dict[str, Any] = {}
    else:
        pk_modelo = modelo_tabela["chave_primaria"]
    pk_banco = [item for item in constraints_banco if item.get("tipo") == "PRIMARY KEY"]
    if pk_modelo.get("situacao") == "identificada":
        _comparar_conjunto_constraints(
            schema, tabela, "PRIMARY KEY", [pk_modelo], pk_banco, divergencias, avisos
        )
    elif pk_modelo.get("situacao") == "referencia_nao_resolvida":
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "PRIMARY KEY",
            "A referência da PK no PDM não foi resolvida.",
        )
    elif "chave_primaria" in modelo_tabela:
        _comparar_conjunto_constraints(
            schema, tabela, "PRIMARY KEY", [], pk_banco, divergencias, avisos
        )

    if "chaves_unicas" in modelo_tabela:
        _comparar_conjunto_constraints(
            schema,
            tabela,
            "UNIQUE",
            modelo_tabela["chaves_unicas"],
            [item for item in constraints_banco if item.get("tipo") == "UNIQUE"],
            divergencias,
            avisos,
        )
    else:
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "UNIQUE",
            "O leitor do PDM não extraiu chaves únicas.",
        )

    checks_extraidos = "checks" in modelo_tabela and all(
        "checks" in coluna for coluna in modelo_tabela.get("atributos", [])
    )
    if checks_extraidos:
        colunas_modelo = _colunas_por_nome(
            modelo_tabela.get("atributos", []),
            "codigo",
        )
        colunas_banco = _colunas_por_nome(
            banco_tabela.get("colunas", []),
            "nome",
        )
        colunas_data = {
            nome.casefold()
            for nome in colunas_modelo.keys() & colunas_banco.keys()
            if _parse_tipo(
                colunas_modelo[nome].get("tipo"),
                colunas_modelo[nome],
                origem_pdm=True,
            )["familia"]
            == "date"
            and _parse_tipo(
                colunas_banco[nome].get("tipo"),
                colunas_banco[nome],
            )["familia"]
            == "date"
        }
        checks_modelo = list(modelo_tabela["checks"])
        for coluna in modelo_tabela.get("atributos", []):
            checks_modelo.extend(
                {**check, "colunas": [coluna.get("codigo")]}
                for check in coluna["checks"]
            )
        _comparar_conjunto_constraints(
            schema,
            tabela,
            "CHECK",
            checks_modelo,
            [item for item in constraints_banco if item.get("tipo") == "CHECK"],
            divergencias,
            avisos,
            colunas_data=colunas_data,
        )
    else:
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "CHECK",
            "O leitor do PDM não extraiu todas as definições CHECK.",
        )

    fks_validas = []
    for item in fks_modelo:
        if item.get("situacao") != "identificado":
            _avisar_nao_comparado(
                avisos, schema, tabela, item.get("constraint_fk", "FK"), "FOREIGN KEY",
                "As referências da FK no PDM não foram totalmente resolvidas.",
            )
        else:
            fks_validas.append(item)
    if relacionamentos_extraidos:
        _comparar_conjunto_constraints(
            schema,
            tabela,
            "FOREIGN KEY",
            fks_validas,
            [item for item in constraints_banco if item.get("tipo") == "FOREIGN KEY"],
            divergencias,
            avisos,
            comparacao_incompleta=len(fks_validas) != len(fks_modelo),
        )
    else:
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "FOREIGN KEY",
            "O leitor do PDM não extraiu os relacionamentos.",
        )

    keys_de_constraints = {
        tuple(modelo_tabela.get("chave_primaria", {}).get("atributos") or [])
    }
    keys_de_constraints.update(
        tuple(item.get("atributos") or [])
        for item in modelo_tabela.get("chaves_unicas", [])
        if item.get("situacao") == "identificada"
    )
    indices_modelo = []
    indices_incompletos = "indices" not in modelo_tabela
    for indice in modelo_tabela.get("indices", []):
        colunas = tuple(indice.get("colunas") or [])
        if not indice.get("definicao_disponivel"):
            indices_incompletos = True
            _avisar_nao_comparado(
                avisos, schema, tabela, indice.get("codigo", "índice"), "índice",
                "As colunas do índice não foram resolvidas no PDM.",
            )
            continue
        if indice.get("unico") and colunas in keys_de_constraints:
            continue
        indices_modelo.append(indice)
    if indices_incompletos:
        _avisar_nao_comparado(
            avisos, schema, tabela, tabela, "índices",
            "O leitor do PDM não extraiu o inventário de índices.",
        )
    else:
        indices_banco = [
            item
            for item in banco_tabela.get("indices", [])
            if not item.get("criado_por_constraint")
        ]
        _comparar_indices(
            schema,
            tabela,
            indices_modelo,
            indices_banco,
            divergencias,
            avisos,
            comparacao_incompleta=indices_incompletos,
        )


def _assinatura_indice(indice: dict[str, Any], do_modelo: bool) -> tuple[Any, ...] | None:
    colunas_brutas = indice.get("colunas") or []
    if do_modelo:
        colunas = tuple((item, True) for item in colunas_brutas if item)
    else:
        colunas = tuple(
            (
                item.get("expressao") or item.get("nome"),
                True,
            )
            for item in colunas_brutas
            if item.get("chave", True)
            and (item.get("expressao") or item.get("nome"))
        )
    if not colunas:
        return None
    unique = indice.get("unico")
    predicado = indice.get("predicado")
    if do_modelo:
        opcoes = indice.get("opcoes_fisicas") or ""
        match = re.search(r"\bwhere\b(.+)$", opcoes, flags=re.IGNORECASE | re.DOTALL)
        predicado = _normalizar_check(match.group(1)) if match else None
    else:
        predicado = _normalizar_check(predicado)
    return colunas, unique, predicado


def _comparar_indices(
    schema: str,
    tabela: str,
    indices_modelo: list[dict[str, Any]],
    indices_banco: list[dict[str, Any]],
    divergencias: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    comparacao_incompleta: bool = False,
) -> None:
    por_assinatura_modelo: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    por_assinatura_banco: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for indice in indices_modelo:
        if indice.get("unico") is None:
            comparacao_incompleta = True
            _avisar_nao_comparado(
                avisos, schema, tabela, indice.get("codigo", "índice"), "índice",
                "A propriedade de unicidade do índice não foi extraída do PDM.",
            )
            continue
        assinatura = _assinatura_indice(indice, True)
        if assinatura is None:
            _avisar_nao_comparado(
                avisos, schema, tabela, indice.get("codigo", "índice"), "índice",
                "O índice não contém colunas suficientes para comparação.",
            )
        else:
            por_assinatura_modelo[assinatura].append(indice)
    for indice in indices_banco:
        assinatura = _assinatura_indice(indice, False)
        if assinatura is not None:
            por_assinatura_banco[assinatura].append(indice)
        else:
            comparacao_incompleta = True
            _avisar_nao_comparado(
                avisos, schema, tabela, indice.get("nome", "índice"), "índice",
                "O índice do banco contém expressão não representada como coluna; não será classificado como divergência.",
            )

    for assinatura in por_assinatura_modelo.keys() | por_assinatura_banco.keys():
        modelos = por_assinatura_modelo.get(assinatura, [])
        bancos = por_assinatura_banco.get(assinatura, [])
        comuns = min(len(modelos), len(bancos))
        for modelo, banco in zip(modelos[:comuns], bancos[:comuns]):
            nome_modelo = modelo.get("codigo") or modelo.get("nome")
            nome_banco = banco.get("nome")
            if nome_modelo and nome_banco and nome_modelo != nome_banco:
                _adicionar_divergencia(
                    divergencias, "NOME_INDICE_DIVERGENTE", schema, tabela,
                    "nome_indice", nome_modelo, nome_banco, gravidade="NOTIFICACAO",
                )
        for item in modelos[comuns:]:
            _adicionar_divergencia(
                divergencias, "INDICE_SOMENTE_NO_PDM", schema, tabela,
                "definicao", item, None,
            )
        for item in bancos[comuns:]:
            if comparacao_incompleta:
                _avisar_nao_comparado(
                    avisos, schema, tabela, item.get("nome", "índice"), "índice",
                    "Há índices sem assinatura completa; não é seguro afirmar que este índice existe somente no banco.",
                )
                continue
            _adicionar_divergencia(
                divergencias, "INDICE_SOMENTE_NO_BANCO", schema, tabela,
                "definicao", None, item,
            )


def _comparar_tabela(
    schema: str,
    modelo_tabela: dict[str, Any],
    tabela_banco: dict[str, Any],
    catalogo_modelo: dict[str, Any],
    divergencias: list[dict[str, Any]],
    inventario: list[dict[str, Any]],
    comentarios: list[dict[str, Any]],
    avisos: list[dict[str, Any]],
    sugestoes: list[dict[str, Any]],
) -> None:
    nome = modelo_tabela["codigo"]
    inventario.append(
        {
            "tipo": "TABELA",
            "schema": schema,
            "tabela": nome,
            "objeto": nome,
            "status": "NOS_DOIS",
        }
    )
    if "comentario" in modelo_tabela and "comentario" in tabela_banco:
        _registrar_comentario(
            comentarios,
            schema,
            nome,
            nome,
            modelo_tabela["comentario"],
            tabela_banco["comentario"],
        )
    else:
        _avisar_nao_comparado(
            avisos, schema, nome, nome, "comentario",
            "O comentário da tabela não foi extraído de um dos catálogos.",
        )
    _comparar_colunas(
        schema,
        modelo_tabela,
        tabela_banco,
        divergencias,
        inventario,
        comentarios,
        avisos,
        sugestoes,
    )
    fks = _fks_modelo_por_tabela(catalogo_modelo).get((schema, nome), [])
    _comparar_chaves_e_indices(
        schema,
        modelo_tabela,
        tabela_banco,
        fks,
        divergencias,
        avisos,
        "relacionamentos" in catalogo_modelo,
    )


def _signature_coluna_rename(
    coluna: dict[str, Any],
    *,
    origem_pdm: bool,
) -> tuple[Any, ...] | None:
    spec = _parse_tipo(
        coluna.get("tipo"),
        coluna,
        origem_pdm=origem_pdm,
    )
    comentario = " ".join(str(coluna.get("comentario") or "").split()).casefold()
    if not comentario or not spec["familia"]:
        return None
    return (
        spec["familia"],
        spec["comprimento"],
        spec["precisao"],
        spec["escala"],
        coluna.get("obrigatorio"),
        comentario,
    )


def _sugerir_renomeacoes_colunas(
    schema: str,
    tabela: str,
    colunas_modelo: dict[str, dict[str, Any]],
    colunas_banco: dict[str, dict[str, Any]],
    sugestoes: list[dict[str, Any]],
) -> None:
    ausentes_modelo = set(colunas_modelo) - set(colunas_banco)
    ausentes_banco = set(colunas_banco) - set(colunas_modelo)
    por_assinatura_modelo: dict[tuple[Any, ...], list[str]] = defaultdict(list)
    por_assinatura_banco: dict[tuple[Any, ...], list[str]] = defaultdict(list)
    for nome in ausentes_modelo:
        assinatura = _signature_coluna_rename(
            colunas_modelo[nome],
            origem_pdm=True,
        )
        if assinatura is not None:
            por_assinatura_modelo[assinatura].append(nome)
    for nome in ausentes_banco:
        assinatura = _signature_coluna_rename(
            colunas_banco[nome],
            origem_pdm=False,
        )
        if assinatura is not None:
            por_assinatura_banco[assinatura].append(nome)
    for assinatura in por_assinatura_modelo.keys() & por_assinatura_banco.keys():
        nomes_modelo = por_assinatura_modelo[assinatura]
        nomes_banco = por_assinatura_banco[assinatura]
        if len(nomes_modelo) == len(nomes_banco) == 1:
            sugestoes.append(
                {
                    "tipo": "POSSIVEL_RENOMEACAO_COLUNA",
                    "gravidade": "REQUER_ANALISE",
                    "schema": schema,
                    "tabela": tabela,
                    "modelo": nomes_modelo[0],
                    "banco": nomes_banco[0],
                    "mensagem": (
                        "Assinatura de tipo, obrigatoriedade e comentário coincide; "
                        "revisar possível renomeação."
                    ),
                }
            )


def _assinatura_tabela_renomeacao(tabela: dict[str, Any], do_modelo: bool) -> tuple[Any, ...] | None:
    colunas = tabela.get("atributos", []) if do_modelo else tabela.get("colunas", [])
    chave = "codigo" if do_modelo else "nome"
    assinaturas = []
    for coluna in colunas:
        spec = _parse_tipo(
            coluna.get("tipo"),
            coluna,
            origem_pdm=do_modelo,
        )
        comentario = " ".join(str(coluna.get("comentario") or "").split()).casefold()
        if not spec["familia"] or not comentario:
            return None
        assinaturas.append(
            (
                _normalizar_identificador(coluna.get(chave)),
                spec["familia"],
                spec["comprimento"],
                spec["precisao"],
                spec["escala"],
                comentario,
            )
        )
    return tuple(sorted(assinaturas)) if assinaturas else None


def comparar_catalogos(
    catalogo_modelo: dict[str, Any],
    catalogo_banco: dict[str, Any],
    schema_excluido: str = SCHEMA_EM_ELABORACAO,
    owners_em_elaboracao: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Compara consolidadas; mantém estruturas de Owner em elaboração no inventário."""
    owners_configurados = owners_em_elaboracao_configurados(owners_em_elaboracao)
    tabelas_modelo: dict[tuple[str, str], dict[str, Any]] = {}
    tabelas_em_elaboracao: dict[tuple[str, str], dict[str, Any]] = {}
    tabelas_em_elaboracao_sem_chave = []
    schemas_modelo = set()
    for tabela in catalogo_modelo.get("tabelas", []):
        schema = _normalizar_identificador(tabela.get("schema"))
        nome = _normalizar_identificador(tabela.get("codigo"))
        if schema:
            schemas_modelo.add(schema)
        if owner_em_elaboracao(tabela, owners_configurados):
            if schema and nome:
                tabelas_em_elaboracao[(schema, nome)] = tabela
            else:
                tabelas_em_elaboracao_sem_chave.append(tabela)
            continue
        if schema and nome:
            tabelas_modelo[(schema, nome)] = tabela

    schemas_banco = _schema_por_nome(catalogo_banco)
    schemas_comparados = sorted(
        schema
        for schema in {chave[0] for chave in tabelas_modelo}
        if schema.casefold() != schema_excluido.casefold()
    )
    avisos: list[dict[str, Any]] = []
    divergencias: list[dict[str, Any]] = []
    inventario: list[dict[str, Any]] = []
    inventario_em_elaboracao: list[dict[str, Any]] = []
    comentarios: list[dict[str, Any]] = []
    sugestoes: list[dict[str, Any]] = []

    estruturas_em_elaboracao = [
        *((schema, nome, tabela) for (schema, nome), tabela in tabelas_em_elaboracao.items()),
        *(
            (
                _normalizar_identificador(tabela.get("schema")) or "",
                _normalizar_identificador(tabela.get("codigo")) or "",
                tabela,
            )
            for tabela in tabelas_em_elaboracao_sem_chave
        ),
    ]
    for schema, nome, tabela in sorted(
        estruturas_em_elaboracao,
        key=lambda item: (item[0].casefold(), item[1].casefold()),
    ):
        owner = dados_owner(tabela)
        inventario_em_elaboracao.append(
            {
                "tipo": "TABELA",
                "object_id": tabela.get("object_id"),
                "owner_object_id": owner.get("object_id"),
                "owner": owner,
                "schema": schema,
                "tabela": nome,
                "objeto": nome,
                "status": "EM_ELABORACAO",
                "colunas": len(tabela.get("atributos", [])),
            }
        )
        for coluna in tabela.get("atributos", []):
            inventario_em_elaboracao.append(
                {
                    "tipo": "COLUNA",
                    "object_id": coluna.get("object_id"),
                    "owner_object_id": owner.get("object_id"),
                    "owner": owner,
                    "schema": schema,
                    "tabela": nome,
                    "objeto": coluna.get("codigo"),
                    "status": "EM_ELABORACAO",
                    "tipo_dado": coluna.get("tipo"),
                    "comentario": coluna.get("comentario"),
                }
            )

    tabelas_por_id = {
        tabela.get("id_objeto"): tabela
        for tabela in catalogo_modelo.get("tabelas", [])
        if tabela.get("id_objeto")
    }
    referencias_em_elaboracao = []
    for referencia in catalogo_modelo.get("relacionamentos", []):
        pai = tabelas_por_id.get(referencia.get("id_tabela_pai"), {})
        filha = tabelas_por_id.get(referencia.get("id_tabela_filha"), {})
        if (
            pai
            and filha
            and owner_em_elaboracao(pai, owners_configurados)
            and not owner_em_elaboracao(filha, owners_configurados)
        ):
            pendencia = {
                "object_id": referencia.get("object_id"),
                "object_id_tabela_filha": filha.get("object_id"),
                "tabela_filha": filha.get("codigo"),
                "schema_filha": filha.get("schema"),
                "owner_filha": dados_owner(filha),
                "object_id_tabela_pai": pai.get("object_id"),
                "tabela_pai": pai.get("codigo"),
                "schema_pai": pai.get("schema"),
                "owner_pai": dados_owner(pai),
                "constraint_fk": referencia.get("constraint_fk"),
                "codigo": referencia.get("codigo"),
                "mensagem": (
                    "Tabela consolidada referencia tabela em elaboração; "
                    "confirmar a dependência antes da implantação."
                ),
            }
            referencias_em_elaboracao.append(pendencia)

    schemas_excluidos = sorted(
        schema
        for schema in schemas_modelo
        if schema.casefold() == schema_excluido.casefold()
    )
    for schema in schemas_excluidos:
        for (schema_tabela, nome), _ in tabelas_modelo.items():
            if schema_tabela == schema:
                inventario.append(
                    {
                        "tipo": "TABELA",
                        "schema": schema,
                        "tabela": nome,
                        "objeto": nome,
                        "status": "FORA_ESCOPO_IMPLANTACAO",
                    }
                )
        avisos.append(
            {
                "categoria": "SCHEMA_EXCLUIDO",
                "gravidade": "NOTIFICACAO",
                "schema": schema,
                "mensagem": (
                    "Analisado pela governança do PDM, excluído das divergências "
                    "de implantação."
                ),
            }
        )

    tabelas_banco: dict[tuple[str, str], dict[str, Any]] = {}
    for schema in schemas_comparados:
        info_schema = schemas_banco.get(schema)
        if info_schema is None:
            avisos.append(
                {
                    "categoria": "SCHEMA_AUSENTE_NO_BANCO",
                    "gravidade": "ERRO",
                    "schema": schema,
                    "mensagem": "Schema proprietário do PDM não foi encontrado no PostgreSQL.",
                }
            )
            continue
        for tabela in info_schema.get("tabelas", []):
            chave = (schema, _normalizar_identificador(tabela.get("nome")))
            if chave not in tabelas_em_elaboracao:
                tabelas_banco[chave] = tabela

    chaves_modelo = {
        chave for chave in tabelas_modelo if chave[0] in schemas_comparados
    }
    chaves_banco = set(tabelas_banco)
    for schema, nome in sorted(chaves_modelo | chaves_banco):
        modelo_tabela = tabelas_modelo.get((schema, nome))
        tabela_banco = tabelas_banco.get((schema, nome))
        if modelo_tabela is None:
            inventario.append(
                {
                    "tipo": "TABELA",
                    "schema": schema,
                    "tabela": nome,
                    "objeto": nome,
                    "status": "SOMENTE_BANCO",
                }
            )
            _adicionar_divergencia(
                divergencias,
                "TABELA_SOMENTE_NO_BANCO",
                schema,
                nome,
                "existencia",
                None,
                nome,
            )
        elif tabela_banco is None:
            inventario.append(
                {
                    "tipo": "TABELA",
                    "schema": schema,
                    "tabela": nome,
                    "objeto": nome,
                    "status": "SOMENTE_PDM",
                }
            )
            _adicionar_divergencia(
                divergencias,
                "TABELA_SOMENTE_NO_PDM",
                schema,
                nome,
                "existencia",
                nome,
                None,
            )
        else:
            _comparar_tabela(
                schema,
                modelo_tabela,
                tabela_banco,
                catalogo_modelo,
                divergencias,
                inventario,
                comentarios,
                avisos,
                sugestoes,
            )

    _sugerir_renomeacoes_tabelas(
        schemas_comparados,
        tabelas_modelo,
        tabelas_banco,
        sugestoes,
    )
    return {
        "schemas_modelo": sorted(schemas_modelo),
        "schemas_comparados": schemas_comparados,
        "schemas_excluidos": schemas_excluidos,
        "divergencias": divergencias,
        "inventario": inventario,
        "inventario_em_elaboracao": inventario_em_elaboracao,
        "inventario_modelagem": inventario + inventario_em_elaboracao,
        "referencias_em_elaboracao": referencias_em_elaboracao,
        "comentarios": comentarios,
        "sugestoes": sugestoes,
        "avisos": avisos,
    }


def _sugerir_renomeacoes_tabelas(
    schemas_comparados: list[str],
    tabelas_modelo: dict[tuple[str, str], dict[str, Any]],
    tabelas_banco: dict[tuple[str, str], dict[str, Any]],
    sugestoes: list[dict[str, Any]],
) -> None:
    for schema in schemas_comparados:
        ausentes_modelo = [
            (nome, tabela)
            for (s, nome), tabela in tabelas_modelo.items()
            if s == schema and (s, nome) not in tabelas_banco
        ]
        ausentes_banco = [
            (nome, tabela)
            for (s, nome), tabela in tabelas_banco.items()
            if s == schema and (s, nome) not in tabelas_modelo
        ]
        por_assinatura_modelo: dict[tuple[Any, ...], list[str]] = defaultdict(list)
        por_assinatura_banco: dict[tuple[Any, ...], list[str]] = defaultdict(list)
        for nome, tabela in ausentes_modelo:
            assinatura = _assinatura_tabela_renomeacao(tabela, True)
            if assinatura is not None:
                por_assinatura_modelo[assinatura].append(nome)
        for nome, tabela in ausentes_banco:
            assinatura = _assinatura_tabela_renomeacao(tabela, False)
            if assinatura is not None:
                por_assinatura_banco[assinatura].append(nome)
        for assinatura in por_assinatura_modelo.keys() & por_assinatura_banco.keys():
            nomes_modelo = por_assinatura_modelo[assinatura]
            nomes_banco = por_assinatura_banco[assinatura]
            if len(nomes_modelo) == len(nomes_banco) == 1:
                sugestoes.append(
                    {
                        "tipo": "POSSIVEL_RENOMEACAO_TABELA",
                        "gravidade": "REQUER_ANALISE",
                        "schema": schema,
                        "tabela": nomes_modelo[0],
                        "modelo": nomes_modelo[0],
                        "banco": nomes_banco[0],
                        "mensagem": (
                            "Colunas, tipos e comentários coincidem; revisar possível "
                            "renomeação antes de qualquer implantação."
                        ),
                    }
                )


def gerar_relatorio_comparacao(
    catalogo_modelo: dict[str, Any],
    catalogo_banco: dict[str, Any],
    comparacao: dict[str, Any],
    governanca: dict[str, Any] | None = None,
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combina diff, governança e estado da baseline para o relatório final."""
    governanca = governanca or {}
    mudancas = comparar_baseline(catalogo_modelo, baseline)
    return {
        "arquivo_modelo": catalogo_modelo.get("arquivo_origem", ""),
        "banco": catalogo_banco.get("banco", ""),
        "versao_postgresql": catalogo_banco.get("versao", ""),
        "tabelas_modelo": len(catalogo_modelo.get("tabelas", [])),
        "colunas_modelo": sum(
            len(tabela.get("atributos", []))
            for tabela in catalogo_modelo.get("tabelas", [])
        ),
        "relacionamentos_modelo": len(
            catalogo_modelo.get("relacionamentos", [])
        ),
        "tabelas_em_elaboracao": sum(
            item.get("tipo") == "TABELA"
            for item in comparacao.get("inventario_em_elaboracao", [])
        ),
        "colunas_em_elaboracao": sum(
            item.get("tipo") == "COLUNA"
            for item in comparacao.get("inventario_em_elaboracao", [])
        ),
        "baseline_disponivel": baseline is not None,
        "comparacao": comparacao,
        "governanca": governanca,
        "baseline": mudancas,
        "inventario_banco": _inventario_banco(catalogo_banco, comparacao),
        "dependencias": catalogo_modelo.get("relacionamentos", []),
        "estruturas_em_elaboracao": comparacao.get(
            "inventario_em_elaboracao", []
        ),
        "referencias_em_elaboracao": comparacao.get(
            "referencias_em_elaboracao", []
        ),
        "pendencias_estruturais_em_elaboracao": governanca.get(
            "resultados_em_elaboracao", []
        ),
        "problemas_leitura": catalogo_modelo.get("problemas_leitura", []),
    }


def _chaves_por_objectid(catalogo: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    objetos: dict[tuple[str, str], dict[str, Any]] = {}
    for tabela in catalogo.get("tabelas", []):
        identidade = tabela.get("object_id")
        if isinstance(identidade, str) and identidade.strip():
            objetos[("tabela", identidade.strip().casefold())] = tabela
        for coluna in tabela.get("atributos", []):
            identidade_coluna = coluna.get("object_id")
            if isinstance(identidade_coluna, str) and identidade_coluna.strip():
                objetos[("coluna", identidade_coluna.strip().casefold())] = coluna
        for tipo, colecao in (
            ("pk", [tabela.get("chave_primaria", {})]),
            ("unique", tabela.get("chaves_unicas", [])),
            ("indice", tabela.get("indices", [])),
        ):
            for item in colecao:
                identidade_item = item.get("object_id")
                if isinstance(identidade_item, str) and identidade_item.strip():
                    objetos[(tipo, identidade_item.strip().casefold())] = {
                        "schema": tabela.get("schema"),
                        "tabela": tabela.get("codigo"),
                        **item,
                    }
    for relacionamento in catalogo.get("relacionamentos", []):
        identidade = relacionamento.get("object_id")
        if isinstance(identidade, str) and identidade.strip():
            objetos[("fk", identidade.strip().casefold())] = relacionamento
    return objetos


def comparar_baseline(
    catalogo_modelo: dict[str, Any],
    baseline: dict[str, Any] | None,
) -> dict[str, list[dict[str, Any]]]:
    """Compara ObjectIDs sem criar nem substituir arquivos de baseline."""
    if baseline is None:
        return {"novos": [], "alterados": [], "removidos": []}
    atuais = _chaves_por_objectid(catalogo_modelo)
    anteriores = _chaves_por_objectid(baseline)
    novos = [
        {
            "tipo": tipo,
            "object_id": objeto.get("object_id") or object_id,
            "objeto": objeto,
        }
        for (tipo, object_id), objeto in atuais.items()
        if (tipo, object_id) not in anteriores
    ]
    removidos = [
        {
            "tipo": tipo,
            "object_id": objeto.get("object_id") or object_id,
            "objeto": objeto,
        }
        for (tipo, object_id), objeto in anteriores.items()
        if (tipo, object_id) not in atuais
    ]
    propriedades_por_tipo = {
        "tabela": (
            "schema", "nome", "codigo", "comentario",
            "owner_object_id", "owner_nome", "owner_codigo",
        ),
        "coluna": (
            "nome", "codigo", "tipo", "comprimento", "precisao", "escala",
            "obrigatorio", "default", "comentario",
        ),
        "pk": ("schema", "tabela", "constraint_pk", "atributos"),
        "unique": ("schema", "tabela", "constraint_pk", "atributos"),
        "indice": ("schema", "tabela", "nome", "codigo", "unico", "colunas"),
        "fk": (
            "schema_filha", "tabela_filha", "schema_pai", "tabela_pai",
            "constraint_fk", "atributos", "regra_exclusao", "regra_atualizacao",
        ),
    }
    alterados = []
    for chave in atuais.keys() & anteriores.keys():
        atual = atuais[chave]
        anterior = anteriores[chave]
        propriedades = propriedades_por_tipo.get(chave[0], ())
        mudancas = {
            propriedade: {
                "baseline": anterior.get(propriedade),
                "atual": atual.get(propriedade),
            }
            for propriedade in propriedades
            if propriedade in atual
            and propriedade in anterior
            and atual.get(propriedade) != anterior.get(propriedade)
        }
        if mudancas:
            alterados.append(
                {
                    "tipo": chave[0],
                    "object_id": atual.get("object_id") or chave[1],
                    "objeto": atual,
                    "mudancas": mudancas,
                }
            )
    return {"novos": novos, "alterados": alterados, "removidos": removidos}


def _inventario_banco(
    catalogo_banco: dict[str, Any],
    comparacao: dict[str, Any],
) -> list[dict[str, Any]]:
    schemas_escopo = set(comparacao.get("schemas_comparados", []))
    tabelas_em_elaboracao = {
        (item.get("schema"), item.get("tabela"))
        for item in comparacao.get("inventario_em_elaboracao", [])
        if item.get("tipo") == "TABELA"
    }
    linhas = []
    for schema in catalogo_banco.get("schemas", []):
        if schema.get("nome") not in schemas_escopo:
            continue
        for tabela in schema.get("tabelas", []):
            if (schema["nome"], tabela.get("nome")) in tabelas_em_elaboracao:
                continue
            linhas.append(
                {
                    "tipo": "TABELA",
                    "schema": schema["nome"],
                    "tabela": tabela.get("nome"),
                    "colunas": len(tabela.get("colunas", [])),
                    "constraints": len(tabela.get("constraints", [])),
                    "indices": len(tabela.get("indices", [])),
                }
            )
        for view in schema.get("views", []):
            linhas.append(
                {
                    "tipo": "VIEW_MATERIALIZADA" if view.get("materializada") else "VIEW",
                    "schema": schema["nome"],
                    "tabela": "",
                    "objeto": view.get("nome"),
                    "colunas": "",
                    "constraints": "",
                    "indices": "",
                    "definicao_disponivel": bool(view.get("definicao")),
                }
            )
        for sequence in schema.get("sequences", []):
            linhas.append(
                {
                    "tipo": "SEQUENCE",
                    "schema": schema["nome"],
                    "tabela": sequence.get("tabela_proprietaria") or "",
                    "objeto": sequence.get("nome"),
                    "colunas": "",
                    "constraints": "",
                    "indices": "",
                    "identity": sequence.get("dependencia") == "i",
                }
            )
    return linhas


def gerar_estatisticas(relatorio: dict[str, Any]) -> dict[str, int]:
    comparacao = relatorio["comparacao"]
    baseline = relatorio["baseline"]
    governanca = relatorio["governanca"]
    divergencias = comparacao["divergencias"]
    return {
        "schemas_comparados": len(comparacao["schemas_comparados"]),
        "objetos_inventariados": len(comparacao["inventario"]),
        "divergencias": len(divergencias),
        "erros": sum(item.get("gravidade") == "ERRO" for item in divergencias),
        "notificacoes": sum(item.get("gravidade") == "NOTIFICACAO" for item in divergencias),
        "requer_analise": sum(item.get("gravidade") == "REQUER_ANALISE" for item in divergencias),
        "comentarios": len(comparacao["comentarios"]),
        "sugestoes_renomeacao": len(comparacao["sugestoes"]),
        "objetos_novos": len(baseline["novos"]),
        "objetos_alterados": len(baseline["alterados"]),
        "objetos_removidos": len(baseline["removidos"]),
        "governanca": len(governanca.get("resultados", [])),
        "avisos": len(comparacao["avisos"]),
    }
