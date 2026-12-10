"""Sugestões de redução de Code com base no glossário local."""
import re


def sugerir_codigo(codigo, limite, glossario):
    """Sugere um Code menor, sem alterar o modelo nem inventar abreviações.

    Preserva prefixo, termos desconhecidos e compostos pendentes. Usa o
    composto mais longo antes de analisar termos simples. Não verifica a
    correspondência semântica com Name nem a existência do Code sugerido.
    """
    if not isinstance(codigo, str) or len(codigo) <= limite:
        return None
    if not re.fullmatch(r'[a-zA-Z0-9]+(?:_[a-zA-Z0-9]+)+', codigo):
        return None
    termos = glossario.get('termos', {})
    if not isinstance(termos, dict):
        raise ValueError('O glossário deve conter um objeto termos.')
    partes = codigo.split('_')
    # Índice dos conceitos: termos mais longos primeiro.
    por_inicio = {}
    for termo, dados in termos.items():
        tokens = termo.upper().split('_')
        por_inicio.setdefault(tokens[0], []).append((tokens, dados))
    for entradas in por_inicio.values():
        entradas.sort(key=lambda item: -len(item[0]))

    segmentos = [(partes[0], None)]  # prefixo técnico
    i = 1
    while i < len(partes):
        encontrado = None
        for tokens, dados in por_inicio.get(partes[i].upper(), []):
            if [p.upper() for p in partes[i:i+len(tokens)]] == tokens:
                encontrado = tokens, dados
                break
        if encontrado is None:
            segmentos.append((partes[i], None))
            i += 1
            continue
        tokens, dados = encontrado
        original = '_'.join(partes[i:i+len(tokens)])
        abrev = dados.get('abreviatura')
        # Não usa candidatos em revisão nem termos sem definição.
        if (dados.get('situacao') not in ('definida_na_planilha', 'mantido_integralmente')
                or not isinstance(abrev, str)
                or not re.fullmatch(r'[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*', abrev)
                or len(abrev) >= len(original)):
            abrev = None
        elif original.isupper():
            abrev = abrev.upper()
        else:
            abrev = abrev.lower()
        segmentos.append((original, abrev))
        i += len(tokens)

    # Para cada comprimento possível, guarda a versão com menos substituições.
    # Em caso de empate, conserva a versão encontrada primeiro.
    estados = {0: ([], [])}
    for original, abrev in segmentos:
        novos = {}
        for tamanho, (nomes, trocas) in estados.items():
            opcoes = [(original, trocas)]
            if abrev:
                opcoes.append((abrev, trocas + [(original, abrev)]))
            for nome, alteracoes in opcoes:
                total = tamanho + len(nome) + bool(nomes)
                if total > limite:
                    continue
                if total not in novos or len(alteracoes) < len(novos[total][1]):
                    novos[total] = (nomes + [nome], alteracoes)
        estados = novos
        if not estados:
            return None
    tamanho, (nomes, trocas) = min(estados.items(), key=lambda item: (len(item[1][1]), -item[0]))
    if not trocas:
        return None
    return {'codigo': '_'.join(nomes), 'tamanho': tamanho,
            'substituicoes': [{'termo': a, 'abreviatura': b} for a, b in trocas]}
