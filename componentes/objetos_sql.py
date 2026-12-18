"""Compara cada restrição sem publicar as árvores usadas na normalização."""
import re
from dataclasses import dataclass

from .comparador import _normalizar_check
from .metodos_indices import descrever


@dataclass
class Objeto:
    nome: str
    colunas: list
    sql: str
    assinatura: tuple | None
    pendencia: str = ""


def _lista(colunas):
    return ", ".join(c or "?" for c in colunas)


def inventariar(tabela, schema, nome, relacionamentos=None):
    banco = relacionamentos is None
    grupos = {k: [] for k in ("PRIMARY_KEY", "UNIQUE", "FOREIGN_KEY", "CHECK", "INDEX")}
    atributos = tabela.get("atributos", [])
    if banco:
        itens = tabela.get("constraints") or []
        for item in itens:
            tipo = item.get("tipo", "").replace(" ", "_")
            if tipo in grupos:
                grupos[tipo].append(item)
    else:
        pk = tabela.get("chave_primaria") or {}
        if pk and pk.get("situacao") != "nao_declarada":
            grupos["PRIMARY_KEY"].append(pk)
        grupos["UNIQUE"].extend(tabela.get("chaves_unicas", []))
        grupos["CHECK"].extend(tabela.get("checks", []))
        for c in atributos:
            grupos["CHECK"].extend(c.get("checks", []))
        grupos["FOREIGN_KEY"].extend(r for r in relacionamentos
                                     if (r.get("schema_filha"), r.get("tabela_filha")) == (schema, nome))
    chaves = [i.get("atributos") for k in ("PRIMARY_KEY", "UNIQUE") for i in grupos[k]]
    for i in tabela.get("indices") or []:
        if banco and i.get("criado_por_constraint"):
            continue
        if not banco and i.get("unico") and i.get("colunas") in chaves and not i.get("opcoes_fisicas"):
            continue
        grupos["INDEX"].append(i)

    for tipo, itens in grupos.items():
        objetos = []
        for item in itens:
            codigo = (item.get("constraint_fk") or item.get("constraint_pk")
                      or item.get("codigo") or item.get("nome") or "")
            colunas = item.get("colunas" if banco else "atributos") or []
            sql = item.get("definicao") or ""
            assinatura = None
            pendencia = ""
            if tipo == "CHECK":
                expr = _normalizar_check(sql)
                if expr and item.get("definicao_disponivel", True):
                    assinatura = (expr,)
                if not banco:
                    colunas = [c["codigo"] for c in atributos if c.get("codigo") and
                               re.search(r"\b" + re.escape(c["codigo"]) + r"\b", sql, re.I)]
                    sql = f"CHECK ({sql.strip()})" if sql else ""
                if not assinatura:
                    pendencia = "Expressão CHECK não disponível."
            elif tipo == "FOREIGN_KEY":
                if not banco:
                    colunas = [j.get("atributo_filha") for j in colunas]
                    pais = [j.get("atributo_pai") for j in item.get("atributos", [])]
                    destino = item.get("schema_pai"), item.get("tabela_pai")
                else:
                    pais = item.get("colunas_referenciadas") or []
                    destino = item.get("schema_referenciado"), item.get("tabela_referenciada")
                if all(destino) and colunas and len(pais) == len(colunas) and all(pais + colunas):
                    assinatura = (tuple(colunas), destino, tuple(pais))
                    sql = sql or f"FOREIGN KEY ({_lista(colunas)}) REFERENCES {'.'.join(destino)} ({_lista(pais)})"
            elif tipo == "INDEX":
                dados = descrever(item, banco)
                colunas = [c for c, _ in dados["colunas"]]
                if dados["completa"]:
                    assinatura = (tuple(dados["colunas"]), dados["predicado"], dados["unico"])
                if dados["unico"] is None:
                    pendencia = "Unicidade do índice não informada."
                if not banco:
                    unico = "UNIQUE " if dados["unico"] else ""
                    opcoes = re.sub(r"^\s*using\s+[\w$]+", "", dados["opcoes_fisicas"] or "", flags=re.I)
                    metodo = f" USING {dados['original']}" if dados["original"] else ""
                    sql = f"CREATE {unico}INDEX {codigo} ON {schema}.{nome}{metodo} ({_lista(colunas)}) {opcoes}"
                    if dados["unico"] is None:
                        sql += " /* unicidade não informada */"
            else:
                if colunas and all(colunas) and item.get("situacao", "identificada") == "identificada":
                    assinatura = tuple(colunas)
                sql = sql or f"{tipo.replace('_', ' ')} ({_lista(colunas)})"
            if not assinatura and not pendencia:
                pendencia = "Colunas ou referências não resolvidas."
            if tipo != "INDEX" and codigo and sql:
                sql = f"CONSTRAINT {codigo} {sql}"
            objetos.append(Objeto(codigo, colunas, sql.strip(), assinatura, pendencia))

        campo = {"PRIMARY_KEY": "chave_primaria", "UNIQUE": "chaves_unicas", "CHECK": "checks"}.get(tipo)
        if tipo == "INDEX":
            disponivel = isinstance(tabela.get("indices"), list)
        elif banco:
            disponivel = isinstance(tabela.get("constraints"), list)
        else:
            disponivel = not campo or campo in tabela
            if tipo == "CHECK":
                disponivel &= all("checks" in c for c in atributos)
        yield tipo, objetos if disponivel else None, itens


def _parear(a, b):
    """Consome cada ocorrência uma única vez, primeiro pela definição."""
    livres = list(range(len(b)))
    pares = {}
    for por_nome in (False, True):
        for i, x in enumerate(a):
            if i in pares:
                continue
            if por_nome:
                opcoes = [j for j in livres if x.nome and x.nome.casefold() == b[j].nome.casefold()]
            else:
                opcoes = [j for j in livres if x.assinatura and x.assinatura == b[j].assinatura]
            if opcoes:
                j = min(opcoes, key=lambda j: x.nome != b[j].nome)
                pares[i] = j
                livres.remove(j)
    return [(x, b[pares[i]] if i in pares else None) for i, x in enumerate(a)] + [(None, b[j]) for j in livres]


ROTULOS = {"baseline": "baseline", "elaboracao": "modelo em elaboração", "postgresql": "PostgreSQL"}


def comparar_objetos(tipo, fontes, a, b):
    if fontes[a] is None or fontes[b] is None:
        fonte = a if fontes[a] is None else b
        yield tipo, [], "NAO_AVALIADA", f"Inventário de {tipo} indisponível em {ROTULOS[fonte]}.", {}
        return
    for x, y in _parear(fontes[a], fontes[b]):
        obj = x or y
        classe = "DIVERGENCIA_ESTRUTURAL"
        nome = obj.nome or f"{tipo} ({_lista(obj.colunas)})"
        if obj.pendencia or (y and y.pendencia):
            classe = "NAO_AVALIADA"
            origem = a if x and x.pendencia else b
            motivo = f"{ROTULOS[origem]} · {(x if origem == a else y).pendencia}"
        elif not x or not y:
            motivo = f"{tipo.replace('_', ' ')} {nome} ausente em {ROTULOS[b if x else a]}."
        elif x.assinatura == y.assinatura:
            continue
        else:
            motivo = {"CHECK": "Expressões CHECK diferentes após normalização.",
                      "INDEX": "Composição, unicidade ou predicado do índice divergente.",
                      "FOREIGN_KEY": "Colunas ou destino da chave estrangeira divergentes."}.get(
                          tipo, "Colunas ou ordem da chave divergentes.")
        pares = {a: x, b: y}
        for f, lista in fontes.items():
            if f not in pares and lista is not None:
                pares[f] = next((o for o in lista if obj.nome and o.nome == obj.nome), None)
                if not pares[f] and obj.assinatura:
                    pares[f] = next((o for o in lista if o.assinatura == obj.assinatura), None)
        yield nome, list(dict.fromkeys(c for o in (x, y) if o for c in o.colunas if c)), classe, motivo, pares

