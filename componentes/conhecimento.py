"""Diagnóstico funcional por evidências dos catálogos PDM, sem acesso ao banco."""
import hashlib
import json
import re
from collections import defaultdict

from .comparacao_estrutural import classificar_schema
from .escopo import owner_em_elaboracao
from .glossario import normalizar_termo
from .perfis import politica


CLASSES = ("DOMINIO", "NEGOCIO", "ASSOCIATIVA", "CONFIGURACAO", "HISTORICO",
           "AUDITORIA", "LOG", "TECNICA", "NAO_CLASSIFICADA")
VINCULOS = ("hus", "rngs", "glossario", "dependencias_funcionais")
AJUSTES = ("classificacao", "conceito", "identificadores", "descritiva", "ativo",
           "valores_documentados", "replicacao", "origem_possivel", "em_elaboracao",
           "observacao", *VINCULOS)


def _normal(texto):
    return normalizar_termo(texto or "").lower().replace("_", " ")


def _valores(fonte, texto):
    """Conserva a grafia e separa exemplos de listas declaradas como domínio."""
    texto = (texto or "").replace("\r", "")
    marcador = re.compile(r"(?im)^\s*(dom[ií]nios?|exemplos?|valores(?: poss[ií]veis| permitidos)?)\s*[:\-]\s*")
    blocos = []
    for m in marcador.finditer(texto):
        resto = texto[m.end():]
        trecho = re.split(r"\n\s*\n|\n\s*(?:fonte|nota|observaç[ãa]o|exemplos?|dom[ií]nios?|regra)\s*:",
                          resto, maxsplit=1, flags=re.I)[0].strip()
        if trecho:
            blocos.append({"fonte": fonte, "rotulo": m[1], "texto": trecho})
    if not blocos:
        itens = re.findall(r"(?m)^[ \t]*\d+[ \t]*[-–:][ \t]*\S.*$", texto)
        if len(itens) >= 2:
            blocos.append({"fonte": fonte, "rotulo": "Lista documentada", "texto": "\n".join(itens)})
    return blocos


def _classificar(nome, comentario, pk, descritiva, ativo, valores, pais, filhos, chaves, colunas):
    texto = _normal(comentario)
    conceito = _normal(nome)
    tem = lambda exp: re.search(exp, conceito) is not None
    menciona = lambda exp: re.search(exp, texto) is not None
    fks = {col for _, cols in pais for col in cols}
    chave_relacional = any(len(c) >= 2 and set(c) <= fks for c in chaves)
    vinculo = menciona(r"\b(associa|associacao|relaciona|vincula|vinculo entre|relacao entre|vinculacao entre|combinacao entre)\b")
    lista = any(_normal(v["rotulo"]).startswith(("dominio", "valores")) or
                re.search(r"(?m)^\s*\d+\s*[-–:]", v["texto"]) for v in valores)
    categoria = tem(r"^(tipo|situacao|modalidade|nivel|categoria|turno|forma|regime|escopo solicitacao|origem|"
                    r"faixa|sexo|cor raca|nacionalidade|condicao|etapa|formato|eixo|acao$|funcionalidade|"
                    r"classificacao brasileira ocupacao|dependencia administrativa|sistema ensino|unidade federativa|municipio|"
                    r"necessidade educacional|rede ensino|area tecnologica|ocupacao cbo|evento)\b")
    vocabulario = menciona(r"^(?:contem |registra |armazena |define )?(?:as |os )?"
                           r"(classificacoes|tipos|situacoes|modalidades|categorias|lista de|dominio|"
                           r"turnos|formas de|niveis de|faixas de|regimes de)\b|tabela de dominio")
    sinais = []
    if pk:
        sinais.append("PK " + ", ".join(pk))
    if descritiva:
        sinais.append("descrição em " + descritiva)
    if ativo:
        sinais.append("controle " + ativo)
    if any(re.search(r"(situacao|sitac|status)", c) for c in colunas):
        sinais.append("indicador de situação")
    if filhos:
        sinais.append(f"referenciada por {len(filhos)} tabela(s)")
    if valores:
        sinais.append("lista ou exemplos documentados")
    if pais:
        sinais.append(f"{len(pais)} FK(s) funcionais")
    if chave_relacional:
        sinais.append("chave composta por FKs")

    def resultado(classe, grau, razao):
        return classe, grau, razao + (". Evidências: " + "; ".join(sinais) if sinais else "") + "."

    if tem(r"\bauditoria\b") and (menciona("auditoria|operacao|alteracao") or any("transacao" in c for c in colunas)):
        return resultado("AUDITORIA", "ALTA", "Registra a rastreabilidade de operações")
    if tem(r"^historico\b") and (pk or menciona("historico|alterac") or pais):
        return resultado("HISTORICO", "ALTA", "O nome funcional e a estrutura indicam histórico de alterações")
    if tem(r"^log\b") and (menciona("log|import|validac|processamento") or any("erro" in c for c in colunas)):
        return resultado("LOG", "ALTA", "Registra eventos ou resultados de processamento")
    if tem(r"arquivo exportado|exportar arquivo|mapeamento nome campo|controle sincronizacao") and texto:
        return resultado("TECNICA", "MEDIA", "Estrutura de apoio a exportação, integração ou mapeamento")
    if tem(r"^(configuracao|parametrizacao|parametro)\b") and (texto or pais):
        return resultado("CONFIGURACAO", "MEDIA", "Define parâmetros ou configurações de processamento")
    if len(pais) >= 2 and (chave_relacional or vinculo or tem(r"^sistema ensino dependencia|^escopo abrangencia") or
                           (not descritiva and len(fks) >= 2 and not filhos and len(colunas - fks - set(pk)) <= 3)):
        return resultado("ASSOCIATIVA", "ALTA" if chave_relacional or vinculo else "MEDIA",
                         "Relaciona entidades por chaves estrangeiras e vínculo documentado ou pouca informação própria")
    if descritiva and (pk or lista):
        if (categoria or vocabulario or (not pais and lista and filhos)) and len(pais) <= 1:
            forte = bool(pk and filhos and (lista or vocabulario))
            return resultado("DOMINIO", "ALTA" if forte else "MEDIA" if pk else "BAIXA",
                             "Conceito de referência com identificador e rótulo descritivo" if pk
                             else "Possível vocabulário documentado sem PK confirmada")
    if not texto and not pais and not filhos:
        return resultado("NAO_CLASSIFICADA", "BAIXA", "Sem comentário ou relações funcionais suficientes")
    if texto and (pk or pais or filhos):
        return resultado("NEGOCIO", "MEDIA", "Entidade ou processo descrito no modelo com identidade ou relações próprias")
    return resultado("NAO_CLASSIFICADA", "BAIXA", "Evidência insuficiente para determinar a finalidade")


def _replicacao(regra, colunas, comentario):
    tecnicos = sorted(c for c in colunas if "sincroniz" in c or c == "ts_atualizacao_origem")
    if regra["perfil"] == "REPLICACAO" or regra.get("origem"):
        return "CONFIGURADA", "Classificação de schemas ou exceção por tabela"
    if tecnicos:
        return "CANDIDATA", "Atributos técnicos: " + ", ".join(tecnicos)
    if re.search(r"(estrutura replicada|recebe dados do|recebidos do microsservico|"
                 r"populada via|carga de dados e feita via|origem microsservico|"
                 r"pertence ao microsservico|atualizados por sincronizacao)", _normal(comentario)):
        return "CANDIDATA", "Comentário indica recebimento ou sincronização externa"
    return "SEM_EVIDENCIA", ""


def diagnosticar(modelos, config, owners):
    registros, por_codigo = {}, defaultdict(list)
    for servico, modelo in sorted(modelos.items()):
        entradas, saidas = defaultdict(set), defaultdict(list)
        for fk in modelo.get("relacionamentos", []):
            pai = (fk.get("schema_pai"), fk.get("tabela_pai"))
            filha = (fk.get("schema_filha"), fk.get("tabela_filha"))
            if not all(pai + filha):
                continue
            cols = tuple(j["atributo_filha"] for j in fk.get("atributos", []) if j.get("atributo_filha"))
            entradas[pai].add(".".join(filha))
            if cols and not all(re.search(r"usuar(?:io)?_(inclusao|incls|atualizacao|atulz|exclusao|acao_historico)", c) for c in cols):
                saidas[filha].append((".".join(pai), cols))

        for t in modelo["tabelas"]:
            schema, codigo = t.get("schema") or "(sem Owner)", t["codigo"]
            chave = schema, codigo
            uid = servico + ":" + (t.get("object_id") or ".".join(chave)).lower()
            if uid in registros:
                raise ValueError(f"Identidade ambígua no catálogo: {uid}")
            cols = {c["codigo"]: c for c in t["atributos"] if c.get("codigo")}
            pk = [v for v in t["chave_primaria"].get("atributos", []) if v]
            nome = re.sub(r"^(?:tb|th|tl)_", "", t.get("nome") or codigo, flags=re.I)
            conceito = nome.replace("_", " ").strip().capitalize()
            comentario = (t.get("comentario") or t.get("descricao") or "").strip()
            bases = {codigo[3:], nome, *(c[3:] for c in pk)}
            rotulos = [c for c in cols if c.startswith(("nm_", "ds_", "sg_", "tx_"))
                       and not re.search("justificativa|observacao|erro|senha|email|arquivo", c)]
            desc = min(rotulos, key=lambda c: (c[3:] not in bases, ("nm", "ds", "sg", "tx").index(c[:2]), len(c)), default=None)
            if not desc and any(c.startswith("cd_") and c[3:] in bases for c in cols):
                desc = next(c for c in cols if c.startswith("cd_") and c[3:] in bases)
            ativo = next((c for c in cols if re.fullmatch(r"(fl|in)_(.*_)?ativ[oa]", c)), None)
            valores = _valores("Tabela", comentario)
            for c in dict.fromkeys([*pk, desc, *(x for x in cols if x.startswith(("nm_", "ds_", "sg_", "cd_")) and x[3:] in bases)]):
                if c in cols:
                    valores.extend(_valores(c, cols[c].get("comentario")))
            pais, filhos = sorted(saidas[chave]), sorted(entradas[chave])
            chaves = [pk] + [u.get("atributos") or [] for u in t.get("chaves_unicas", [])]
            funcionais = {c for c in cols if not re.search(r"usuar(?:io)?_(inclusao|incls|atualizacao|atulz)|^ts_|justificativa|^fl_", c)}
            classe, grau, razao = _classificar(nome, comentario, pk, desc, ativo, valores, pais, filhos, chaves, funcionais)
            regra = politica(config, schema, codigo, classificar_schema(schema, config))
            replica, motivo = _replicacao(regra, cols, comentario)
            evidencia = [t.get("nome"), comentario, chaves, pais, filhos,
                         sorted((c, v.get("tipo"), v.get("comentario")) for c, v in cols.items())]
            assinatura = hashlib.sha256(json.dumps(evidencia, ensure_ascii=False).encode()).hexdigest()
            linha = dict(id=uid, microsservico=servico, schema=schema, tabela=codigo, conceito=conceito,
                         comentario=comentario, identificadores=pk, descritiva=desc, ativo=ativo,
                         valores_documentados=valores, consumidoras=filhos, referencias=sorted({p for p, _ in pais}),
                         replicacao=replica, evidencia_replicacao=motivo, origem_possivel=regra.get("origem"),
                         em_elaboracao=owner_em_elaboracao(t, owners) or regra["perfil"] == "EM_ELABORACAO",
                         sugestao=classe, classificacao=classe, confianca=grau, justificativa=razao,
                         assinatura=assinatura, observacao="", **{k: [] for k in VINCULOS})
            registros[uid] = linha
            por_codigo[codigo].append((linha, set(cols)))
    for grupo in por_codigo.values():
        for linha, cols in grupo:
            if linha["replicacao"] == "SEM_EVIDENCIA" or linha["origem_possivel"]:
                continue
            candidatos = [r for r, outras in grupo if r["microsservico"] != linha["microsservico"]
                          and r["replicacao"] == "SEM_EVIDENCIA" and not r["em_elaboracao"]
                          and linha["identificadores"] and linha["identificadores"] == r["identificadores"]
                          and len(outras & cols) >= 2]
            if len(candidatos) == 1:
                outro = candidatos[0]
                linha["origem_possivel"] = outro["schema"] + "." + outro["tabela"]
                linha["evidencia_replicacao"] += ". Origem sugerida por código, PK e atributos comuns"
    return registros


def revisar(inferencias, anterior, decisoes, completo=False):
    """O estado mantém ausências e a última evidência mesmo após a confirmação."""
    catalogo, relatorio = {}, []
    for uid in sorted(set(inferencias) | set(anterior)):
        previa = anterior.get(uid)
        ausente = uid not in inferencias
        dados = previa["inferencia"] if ausente else inferencias[uid]
        decisao = decisoes.setdefault(uid, {
            "referencia": ".".join(dados[c] for c in ("schema", "tabela")),
            "confirmada": False, "ajustes": {},
        })
        ajustes = decisao.get("ajustes", {})
        confirmada = decisao.get("confirmada", False)
        if type(confirmada) is not bool or not isinstance(ajustes, dict) or set(ajustes) - set(AJUSTES):
            raise ValueError(f"Decisão inválida para {uid}.")
        if confirmada and not ajustes.get("classificacao"):
            raise ValueError(f"Informe ajustes.classificacao para confirmar {uid}.")
        linha = {**dados, **ajustes, "confirmada": confirmada}
        if linha["classificacao"] not in CLASSES or type(linha["em_elaboracao"]) is not bool:
            raise ValueError(f"Classificação ou elaboração inválida para {uid}.")
        if linha["replicacao"] not in ("CONFIGURADA", "CANDIDATA", "SEM_EVIDENCIA", "SIM", "NAO"):
            raise ValueError(f"Replicação inválida para {uid}.")
        for campo in ("identificadores", "valores_documentados", *VINCULOS):
            if not isinstance(linha[campo], list):
                raise ValueError(f"{campo} deve ser lista para {uid}.")
        if linha["replicacao"] == "NAO" and "origem_possivel" not in ajustes:
            linha["origem_possivel"] = None
        if ausente:
            estado = "AUSENTE"
        elif not previa:
            estado = "NOVA"
        elif (previa["ausente"] or previa["inferencia"] != dados
              or any(previa["registro"][k] != linha[k] for k in AJUSTES)):
            estado = "ALTERADA"
        else:
            estado = "CONFIRMADA" if confirmada else "PENDENTE"
        linha["estado"] = estado
        catalogo[uid] = {"inferencia": dados, "ajustes": ajustes, "ausente": ausente, "registro": linha}
        if completo or estado != "CONFIRMADA":
            relatorio.append(linha)
    return catalogo, sorted(relatorio, key=lambda r: (r["microsservico"], r["schema"], r["tabela"]))


def produzir(modelos, classificacoes, owners, pasta, local, salvar, completo=False):
    from collections import Counter
    from datetime import datetime
    from pathlib import Path
    from .excel_conhecimento import exportar

    def abrir(arquivo, chave):
        if not arquivo.exists():
            return {}
        dados = json.loads(arquivo.read_text(encoding="utf-8-sig"))
        if dados.get("versao") != 1 or not isinstance(dados.get(chave), dict):
            raise ValueError(f"Estrutura inválida em {arquivo.name}.")
        return dados[chave]

    local, pasta = Path(local), Path(pasta)
    arquivo_estado = local / "catalogo_conhecimento.json"
    arquivo_decisoes = local / "decisoes_conhecimento.json"
    anterior = abrir(arquivo_estado, "tabelas")
    decisoes = abrir(arquivo_decisoes, "decisoes")
    quantidade = len(decisoes)
    if any(not isinstance(d, dict) for d in decisoes.values()):
        raise ValueError("Cada decisão da AD deve ser um objeto JSON.")
    inferencias = diagnosticar(modelos, classificacoes, owners)
    catalogo, linhas = revisar(inferencias, anterior, decisoes, completo)
    atuais = [item["registro"] for item in catalogo.values() if not item["ausente"]]
    agora = datetime.now().astimezone()
    fontes = {s: {"arquivo": m["arquivo_origem"], "tabelas": len(m["tabelas"])} for s, m in modelos.items()}
    resumo = {"ativas": len(atuais), "exibidas": len(linhas),
              "por_classe": dict(Counter(i["classificacao"] for i in atuais)),
              "estados": dict(Counter(v["registro"]["estado"] for v in catalogo.values())),
              "pendentes": sum(not i["confirmada"] for i in atuais),
              "em_elaboracao": sum(i["em_elaboracao"] for i in atuais)}
    cabecalho = {"versao": 1, "gerado_em": agora.isoformat(), "modelos": fontes, "resumo": resumo}
    relatorio = {**cabecalho, "completo": completo, "tabelas": linhas,
                 "candidatas_dominio": [i["id"] for i in linhas if i["classificacao"] == "DOMINIO"]}
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"conhecimento_{agora:%Y%m%d_%H%M%S_%f}.json"
    exportar(relatorio, destino.with_suffix(".xlsx"))
    salvar(relatorio, destino)
    if len(decisoes) != quantidade or not arquivo_decisoes.exists():
        salvar({"versao": 1, "decisoes": decisoes}, arquivo_decisoes)
    salvar({**cabecalho, "tabelas": catalogo}, arquivo_estado)
    return destino, resumo
