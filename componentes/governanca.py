"""Validação de nomenclatura e documentação por linha de base."""


def indexar_objetos(catalogo):
    """Indexa tabelas e colunas pelo ObjectID persistente do PDM."""
    objetos = {}

    def incluir(tipo, objeto, tabela):
        identidade = (objeto.get("object_id") or "").strip()
        codigo = objeto.get("codigo", "")
        caminho = codigo if tipo == "tabela" else f"{tabela}.{codigo}"
        if not identidade:
            raise ValueError(f"ObjectID ausente: {caminho}")
        chave = (tipo, identidade)
        if chave in objetos:
            raise ValueError(f"ObjectID repetido: {caminho}")
        if not isinstance(codigo, str) or not codigo.strip():
            raise ValueError(f"Code ausente ou inválido: {caminho}")
        if "comentario" not in objeto:
            raise ValueError(f"Propriedade comentario não extraída: {caminho}")
        comentario = objeto["comentario"]
        if comentario is None:
            comentario = ""
        if not isinstance(comentario, str):
            raise ValueError(f"Comentário inválido: {caminho}")
        objetos[chave] = {
            "tipo": tipo,
            "codigo": codigo,
            "comentario": comentario.strip(),
            "caminho": caminho,
        }

    for tabela in catalogo["tabelas"]:
        incluir("tabela", tabela, tabela.get("codigo", ""))
        for coluna in tabela["atributos"]:
            incluir("coluna", coluna, tabela["codigo"])
    return objetos


def validar_governanca(catalogo_atual, catalogo_base, padroes):
    """Classifica violações novas e preexistentes, por propriedade."""
    atual = indexar_objetos(catalogo_atual)
    base = indexar_objetos(catalogo_base)
    if atual and base and not (atual.keys() & base.keys()):
        raise ValueError("Nenhum ObjectID em comum. Confira se os catálogos são versões do mesmo modelo.")

    regras_comentario = padroes.get("comentario_obrigatorio", {})
    resultados = []

    for chave, objeto in atual.items():
        anterior = base.get(chave)
        tipo = objeto["tipo"]
        limite = padroes["limite_nome_tabela" if tipo == "tabela" else "limite_nome_coluna"]
        regras = [
            ("AD001" if tipo == "tabela" else "AD002", "codigo",
             len(objeto["codigo"]) > limite,
             f"Code com {len(objeto['codigo'])} caracteres; máximo: {limite}."),
        ]
        if regras_comentario.get(tipo, True):
            regras.append(("AD010" if tipo == "tabela" else "AD014", "comentario",
                           not objeto["comentario"], "Comentário obrigatório não preenchido."))

        for regra, propriedade, viola, mensagem in regras:
            if not viola:
                continue
            legado = anterior is not None and anterior[propriedade] == objeto[propriedade]
            resultados.append({
                "regra": regra,
                "objeto": objeto["caminho"],
                "propriedade": propriedade,
                "situacao": "LEGADO" if legado else "NAO_CONFORME",
                "mensagem": mensagem,
            })

    return {
        "objetos_analisados": len(atual),
        "objetos_novos": len(atual.keys() - base.keys()),
        "resultados": resultados,
    }
