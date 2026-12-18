"""Correspondência de índices sem usar o próprio método como critério."""
import re

from .comparador import _normalizar_check


def descrever(indice, banco):
    colunas = indice.get("colunas") or []
    metodo = indice.get("metodo")
    if banco:
        nome = indice.get("nome")
        predicado = indice.get("predicado")
        composicao = [(c.get("nome"), c.get("chave", True)) for c in colunas]
        original = metodo
        origem = "PG_CATALOG" if metodo else "EXTRACAO_INCONCLUSIVA"
        completa = all(c.get("nome") and c.get("expressao") in (None, c["nome"]) for c in colunas)
    else:
        nome = indice.get("codigo") or indice.get("nome")
        opcoes = indice.get("opcoes_fisicas") or ""
        where = re.search(r"\bwhere\s+(.+)$", opcoes, re.I | re.S)
        predicado = where.group(1) if where else None
        composicao = [(c, True) for c in colunas]
        completa = indice.get("definicao_disponivel") and all(colunas)
        original = indice.get("metodo_original", metodo)
        origem = indice.get("origem_metodo", "EXPLICITO" if metodo else "EXTRACAO_INCONCLUSIVA")
        # Catálogos anteriores só permitem recuperar USING explícito.
        if "origem_metodo" not in indice and not metodo:
            using = re.match(r"^\s*using\s+([a-z_][\w$]*)(?=\s|;|$)", opcoes, re.I)
            if using:
                original = metodo = using.group(1)
                origem = "EXPLICITO"
    return {
        "indice": nome, "colunas": composicao, "unico": indice.get("unico"),
        "predicado": _normalizar_check(predicado), "completa": bool(completa and colunas),
        "original": original, "metodo": metodo.lower() if metodo else None, "origem": origem,
        "opcoes_fisicas": indice.get("opcoes_fisicas"),
        "propriedades_metodo": indice.get("propriedades_metodo", []),
    }


def _candidatos(item, outros):
    if not item["completa"]:
        return []
    pares = [i for i in outros if i["completa"] and i["colunas"] == item["colunas"]
             and i["predicado"] == item["predicado"]
             and (None in (item["unico"], i["unico"]) or item["unico"] == i["unico"])]
    nomes = [i for i in pares if item["indice"] and i["indice"] == item["indice"]]
    return nomes or pares


def par(item, origem, destino):
    """Exige correspondência unívoca nos dois sentidos, inclusive para a terceira fonte."""
    candidatos = _candidatos(item, destino)
    if len(candidatos) == 1:
        inversos = _candidatos(candidatos[0], origem)
        if len(inversos) == 1 and inversos[0] is item:
            return candidatos[0]
    return None


def comparar_indices(fontes, a, b):
    usados = set()
    for lado, outro in ((a, b), (b, a)):
        for item in fontes[lado]:
            if id(item) in usados:
                continue
            valores = {f: par(item, fontes[lado], lista) if f != lado else item
                       for f, lista in fontes.items()}
            alvo = valores[outro]
            if alvo is not None:
                usados.add(id(alvo))
            if not item["completa"]:
                status, motivo = "NAO_AVALIADA", "Composição do índice incompleta."
            elif alvo is None:
                if _candidatos(item, fontes[outro]) or any(not i["completa"] for i in fontes[outro]):
                    status, motivo = "NAO_AVALIADA", "Correspondência ambígua ou incompleta."
                else:
                    status, motivo = "NAO_APLICAVEL", "Sem índice correspondente pela composição."
            elif not item["metodo"] or not alvo["metodo"]:
                status, motivo = "NAO_AVALIADA", "Método não confirmado em uma das fontes."
            elif item["metodo"] != alvo["metodo"]:
                status, motivo = "DIVERGENCIA_ESTRUTURAL", "Métodos diferentes para a mesma composição."
            else:
                status, motivo = "IGUAL", "Mesmo método para a mesma composição."
            yield item["indice"] or str(item["colunas"]), status, motivo, valores
