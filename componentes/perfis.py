"""Políticas de finalidade, independentes das diferenças de implantação."""
import re
from collections import defaultdict

from .comparador import _parse_tipo


PERFIS = {"NEGOCIO", "REPLICACAO", "AUDITORIA", "EM_ELABORACAO", "NAO_CLASSIFICADA"}


def perfil(valor):
    if not isinstance(valor, str):
        raise ValueError("O perfil precisa ser textual.")
    valor = valor.upper()
    valor = {"SINCRONIZACAO": "REPLICACAO", "NAO_CLASSIFICADO": "NAO_CLASSIFICADA"}.get(valor, valor)
    if valor not in PERFIS:
        raise ValueError(f"Perfil inválido: {valor}")
    return valor


def politica(config, schema, tabela, categoria):
    regra = config.get("tabelas", {}).get(f"{schema}.{tabela}", {})
    nome = perfil(regra.get("perfil", categoria))
    return {**config.get("perfis", {}).get(nome, {}), **regra, "perfil": nome}


def estrategia(c):
    if not c:
        return None
    if c.get("identity") in (True, "a", "d"):
        return "identity"
    if str(c.get("tipo")).lower().strip() in {"serial", "bigserial", "smallserial", "serial2", "serial4", "serial8"}:
        return "sequence"
    if re.match(r"^\s*(?:pg_catalog\.)?nextval\s*\(", c.get("default") or "", re.I):
        return "sequence"
    return "nenhuma"


def validar_politicas(catalogos, regras):
    banco = {(s["nome"], t["nome"]): t for s in catalogos["postgresql"]["schemas"]
             for t in s.get("tabelas", [])}
    modelos = {f: {(t.get("schema"), t.get("codigo")): t for t in (catalogos[f] or {}).get("tabelas", [])}
               for f in ("baseline", "elaboracao")}
    apontamentos = []
    fks = defaultdict(set)
    for f in modelos:
        for fk in (catalogos[f] or {}).get("relacionamentos", []):
            chave = fk.get("schema_filha"), fk.get("tabela_filha")
            fks[f, chave].update(j.get("atributo_filha") for j in fk.get("atributos", []))
    for chave, regra in regras.items():
        s, t = chave
        finalidade = regra["perfil"]
        if finalidade == "EM_ELABORACAO":
            continue
        tabela = banco.get(chave)
        colunas = {c["nome"]: c for c in (tabela or {}).get("colunas", [])}
        for fk in (tabela or {}).get("constraints", []):
            if fk.get("tipo") == "FOREIGN KEY":
                fks["postgresql", chave].update(fk.get("colunas", []))

        def emitir(modo, coluna, prop, motivo, valores, pendente=False):
            linha = dict(schema=s, tabela=t, coluna=coluna, objeto=coluna or t,
                         tipo_objeto="COLUNA" if coluna else "TABELA", perfil=finalidade,
                         propriedade=prop, modalidade=modo, motivo=motivo,
                         classificacao="NAO_AVALIADA" if pendente else "DIVERGENCIA_ESTRUTURAL")
            if modo == "origem_replica":
                campo = next((k for k, v in regra.get("campos", {}).items() if v == coluna), None)
                linha.update(tabela_origem=regra.get("origem"), campo_origem=campo,
                             valor_origem=valores[0], valor_replica=valores[2])
                valores = [None, None, None]
            for fonte, valor in zip(("baseline", "em_elaboracao", "postgresql"), valores):
                linha["valor_" + fonte] = valor
                linha["estado_" + fonte] = "AVALIADO" if valor is not None else "AUSENTE"
                if modo == "origem_replica" or catalogos[fonte.replace("em_elaboracao", "elaboracao")] is None:
                    linha["estado_" + fonte] = "NAO_APLICA"
            apontamentos.append(linha)

        ids = set(regra.get("identificadores", []))
        if finalidade == "REPLICACAO":
            origem = regra.get("origem", "")
            campos = regra.get("campos", {})
            fonte = banco.get(tuple(origem.split(".")))
            originais = {c["nome"]: c for c in (fonte or {}).get("colunas", [])}
            if not campos or not origem:
                emitir("origem_replica", None, "cobertura", "Cobertura pendente. Informe origem e campos necessários.",
                       [origem or None, None, t], True)
            elif fonte is None or tabela is None:
                emitir("origem_replica", None, "existencia", "Tabela de origem indisponível." if not fonte else
                       "Tabela de réplica ausente no PostgreSQL.", [origem if fonte else None, None, t if tabela else None], fonte is None)
            if fonte:
                pk = {c for k in fonte.get("constraints", []) if k.get("tipo") == "PRIMARY KEY" for c in k["colunas"]}
                ids.update(dest for src, dest in campos.items() if src in pk)
            for col in sorted(ids - set(campos.values()) if campos else []):
                emitir("origem_replica", col, "cobertura", "Identificador recebido sem mapeamento de origem.",
                       [None, None, col], True)
            requisitos = [(dest, src, originais.get(src)) for src, dest in campos.items() if fonte]
            requisitos += [(dest, "Campo técnico", {"tipo": tipo}) for dest, tipo in regra.get("tecnicos", {}).items()]
            for dest, src, esperado in requisitos:
                if not tabela:
                    continue
                real = colunas.get(dest)
                if not esperado or not real:
                    emitir("origem_replica", dest, "existencia",
                           f"Campo {src} indisponível na origem." if not esperado else f"Campo necessário {dest} ausente na réplica.",
                           [src, None, dest if real else None], not esperado)
                    continue
                if not esperado.get("tipo") and src == "Campo técnico":
                    continue
                x, y = [_parse_tipo(c.get("tipo"), c) for c in (esperado, real)]
                for prop, rotulo in (("familia", "Tipo físico"), ("comprimento", "Comprimento"),
                                     ("precisao", "Precisão"), ("escala", "Escala")):
                    if x[prop] != y[prop] or (prop == "familia" and not x[prop]):
                        emitir("origem_replica", dest, "tipo" if prop == "familia" else prop,
                               f"{rotulo} incompatível entre {src} e {dest}.",
                               [x[prop], None, y[prop]], prop == "familia" and not all([x[prop], y[prop]]))
                        if prop == "familia":
                            break

        copiados = set(regra.get("copiados", [])) if finalidade == "AUDITORIA" else set()
        permitidos = set(regra.get("permitir_geracao", []))
        if finalidade == "AUDITORIA":
            permitidos.update(regra.get("ids_tecnicos", []))
        por_fonte = {f: {c["codigo"]: c for c in mapa.get(chave, {}).get("atributos", [])}
                     for f, mapa in modelos.items()}
        por_fonte["postgresql"] = colunas
        for col in sorted(set().union(*por_fonte.values()) - permitidos):
            motivos = defaultdict(list)
            valores = []
            for f, atributos in por_fonte.items():
                geracao = estrategia(atributos.get(col))
                valores.append(geracao)
                if geracao not in {"sequence", "identity"}:
                    continue
                if col in ids and finalidade == "REPLICACAO":
                    causa = "identificador recebido da origem"
                elif col in copiados:
                    causa = "identificador de negócio copiado para auditoria"
                elif col in fks[f, chave]:
                    causa = "chave estrangeira que recebe o identificador do pai"
                else:
                    continue
                motivos[causa].append({"baseline": "baseline", "elaboracao": "elaboração", "postgresql": "PostgreSQL"}[f])
            if motivos:
                detalhe = ". ".join(f"{causa} ({', '.join(fontes)})" for causa, fontes in motivos.items())
                emitir("governanca_geracao", col, "geracao", f"Geração automática indevida em {detalhe}.", valores)
    return apontamentos
