"""Resumo por identidade física e simulação de retenção."""
from collections import defaultdict
import re


def consolidar(lote, schemas_banco):
    tabelas = defaultdict(set)
    objetos = defaultdict(set)
    modelos = {}
    for r in lote:
        nome = r["microsservico"]
        fontes = {}
        for fonte, itens in r["mapa_tabelas"].items():
            schemas = {t["schema"] for t in itens}
            fontes[fonte] = {"schemas": sorted(schemas), "ausentes_no_banco": sorted(schemas - schemas_banco)}
            for t in itens:
                tabelas[fonte, t["schema"], t["tabela"]].add(nome)
        modelos[nome] = {
            "fontes": fontes, "sem_owner": r["tabelas_sem_owner"],
            "sem_classificacao": [s["schema"] for s in r["schemas"]
                                  if s["escopo"] == "NO_MODELO" and s["categoria"] == "nao_classificado"],
        }
    for r in lote:
        for modo, resumo in r["modalidades"].items():
            if resumo["status"] == "APLICAVEL":
                objetos.setdefault(modo, set())
        for linha in r["diferencas"]:
            if linha["classificacao"] != "DIVERGENCIA_ESTRUTURAL":
                continue
            modo = linha["modalidade"]
            s, t = linha["schema"], linha["tabela"]
            # A tabela só no banco pode estar em outro PDM do mesmo schema.
            if (modo.endswith("_postgresql") and linha["tipo_objeto"] == "TABELA"
                    and linha["propriedade"] == "existencia" and linha["valor_postgresql"] is True
                    and tabelas.get((modo.removesuffix("_postgresql"), s, t))):
                continue
            objetos[modo].add((s, t, linha["tipo_objeto"], linha["objeto"]))
    return {
        "modelos": modelos,
        "tabelas_distintas": {f: sum(k[0] == f for k in tabelas) for f in {k[0] for k in tabelas}},
        "compartilhadas": [
            {"fonte": f, "schema": s, "tabela": t, "modelos": sorted(nomes)}
            for (f, s, t), nomes in sorted(tabelas.items()) if len(nomes) > 1
        ],
        "objetos_com_divergencia_estrutural": {m: len(itens) for m, itens in objetos.items()},
    }


def previa_retencao(pasta, manter):
    if manter < 1:
        raise ValueError("Mantenha ao menos uma execução por modelo.")
    grupos = defaultdict(lambda: defaultdict(list))
    for arquivo in pasta.iterdir():
        m = re.fullmatch(r"comparacao_estrutural_(.+)_(\d{8}_\d{6}_\d{6})\.(json|csv|html)", arquivo.name)
        if m and arquivo.is_file() and not arquivo.is_symlink():
            grupos[m[1]][m[2]].append(arquivo)
    return sorted(
        arquivo for execucoes in grupos.values()
        for identificador in sorted(execucoes, reverse=True)[manter:]
        for arquivo in execucoes[identificador]
    )
