"""Validação de Name e Code com vocabulário local; não altera o PDM."""
import re
import unicodedata

FORMATO = re.compile(r'[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z')
PREFIXOS = set('tb th tl id nm dt ts qt fl in nu pc md sg sq tx vl cd cg dd ds hr'.split())


def normalizar_nome(valor):
    sem_acento = ''.join(c for c in unicodedata.normalize('NFD', valor)
                         if not unicodedata.combining(c))
    return re.sub(r'\s+', '_', sem_acento.lower().strip())


def _abreviatura_oficial(termo, dados):
    abreviatura = dados.get('abreviatura')
    return (
        isinstance(abreviatura, str)
        and bool(FORMATO.fullmatch(normalizar_nome(abreviatura)))
        and normalizar_nome(abreviatura) != normalizar_nome(termo)
        and dados.get('situacao') == 'definida_na_planilha'
    )


def _sigla_oficial(termo, dados):
    if dados.get('tipo') == 'SIGLA':
        return True
    partes = normalizar_nome(termo).split('_')
    conectores = {'a', 'as', 'da', 'das', 'de', 'do', 'dos', 'e'}
    iniciais = ''.join(
        parte[0] for parte in partes if parte and parte not in conectores
    )
    abreviatura = dados.get('abreviatura')
    return (
        _abreviatura_oficial(termo, dados)
        and isinstance(abreviatura, str)
        and normalizar_nome(abreviatura) == iniciais
        and len(iniciais) > 1
    )


def _analisar_codigo(codigo, glossario):
    formas = []
    for termo, dados in glossario.get('termos', {}).items():
        formas.append((normalizar_nome(termo).split('_'), 'completa'))
        if _abreviatura_oficial(termo, dados):
            formas.append((
                normalizar_nome(dados['abreviatura']).split('_'),
                'oficial',
            ))
        for chave in ('rejeitadas_documento_anterior', 'rejeitadas'):
            rejeitadas = dados.get(chave, [])
            if not isinstance(rejeitadas, list):
                continue
            for rejeitada in rejeitadas:
                if isinstance(rejeitada, str) and rejeitada.strip():
                    formas.append((
                        normalizar_nome(rejeitada).split('_'),
                        'rejeitada',
                    ))

    partes = normalizar_nome(codigo).split('_')
    if partes and partes[0] in PREFIXOS:
        partes = partes[1:]
    desconhecidos = []
    rejeitados = []
    indice = 0
    while indice < len(partes):
        correspondencias = [
            (tokens, tipo)
            for tokens, tipo in formas
            if partes[indice:indice + len(tokens)] == tokens
        ]
        if not correspondencias:
            desconhecidos.append(partes[indice])
            indice += 1
            continue
        maior = max(len(tokens) for tokens, _ in correspondencias)
        correspondencias = [
            (tokens, tipo)
            for tokens, tipo in correspondencias
            if len(tokens) == maior
        ]
        autorizadas = [
            item for item in correspondencias
            if item[1] != 'rejeitada'
        ]
        selecionadas = autorizadas or correspondencias
        if not autorizadas:
            rejeitados.append('_'.join(selecionadas[0][0]))
        indice += maior
    return sorted(set(desconhecidos)), sorted(set(rejeitados))


def _segmentar(nome, glossario, termo_tecnico=None):
    termos = glossario.get('termos', {})
    if not isinstance(termos, dict):
        raise ValueError('O glossário deve conter um objeto termos.')
    indice = {}
    siglas = set()
    siglas_por_abreviatura = {}
    dados_por_termo = {}
    abreviacoes = {}
    for termo, dados in termos.items():
        termo_normalizado = normalizar_nome(termo)
        dados_por_termo[termo_normalizado] = dados
        tokens = termo_normalizado.split('_')
        indice.setdefault(tokens[0], []).append((tokens, dados))
        if _abreviatura_oficial(termo, dados):
            abrev = normalizar_nome(dados['abreviatura'])
            if _sigla_oficial(termo, dados):
                siglas.add(abrev)
                siglas_por_abreviatura.setdefault(abrev, []).append(
                    termo_normalizado
                )
            else:
                abreviacoes.setdefault(abrev, []).append(termo_normalizado)
        for chave in ('rejeitadas_documento_anterior', 'rejeitadas'):
            rejeitadas = dados.get(chave, [])
            if not isinstance(rejeitadas, list):
                continue
            for rejeitada in rejeitadas:
                if isinstance(rejeitada, str) and rejeitada.strip():
                    abreviacoes.setdefault(
                        normalizar_nome(rejeitada), []
                    ).append(termo_normalizado)
    for entradas in indice.values():
        entradas.sort(key=lambda x: -len(x[0]))
    partes = nome.split('_')
    segmentos, desconhecidos, abreviados = [], [], []
    i = 0
    while i < len(partes):
        p = partes[i]
        if i == 0 and p in PREFIXOS:
            i += 1
            continue
        if i == 1 and p == termo_tecnico:
            segmentos.append((p, None, False, False, ()))
            i += 1
            continue
        match = next(((t, d) for t, d in indice.get(p, [])
                      if partes[i:i+len(t)] == t), None)
        if match:
            tokens, dados = match
            original = '_'.join(tokens)
            abrev = dados.get('abreviatura')
            pendente = dados.get('situacao') == 'revisar'
            if (dados.get('situacao') != 'definida_na_planilha' or not isinstance(abrev, str)
                    or not FORMATO.fullmatch(normalizar_nome(abrev))
                    or normalizar_nome(abrev) == original):
                abrev = None
            else:
                abrev = normalizar_nome(abrev)
            segmentos.append((original, abrev, dados.get('tipo') == 'SIGLA', pendente, ()))
            i += len(tokens)
            continue
        sigla = next(
            (
                abrev for abrev in sorted(
                    siglas_por_abreviatura,
                    key=lambda item: (-len(item.split('_')), item),
                )
                if partes[i:i + len(abrev.split('_'))] == abrev.split('_')
            ),
            None,
        )
        if sigla:
            conceitos = sorted(set(siglas_por_abreviatura[sigla]))
            if len(conceitos) == 1:
                conceito = conceitos[0]
                dados = dados_por_termo[conceito]
                abrev = normalizar_nome(dados['abreviatura'])
                segmentos.append((conceito, abrev, True, False, ()))
            else:
                desconhecidos.append(sigla)
                segmentos.append((sigla, None, True, True, ()))
            i += len(sigla.split('_'))
            continue
        resto = '_'.join(partes[i:])
        abreviada = next((a for a in sorted(abreviacoes, key=lambda a: (-len(a), a))
                          if (resto == a or resto.startswith(a + '_')) and a not in siglas), None)
        if abreviada:
            abreviados.append(abreviada)
            segmentos.append((abreviada, None, False, True, ()))
            i += len(abreviada.split('_'))
        else:
            if not p.isdigit():
                desconhecidos.append(p)
            segmentos.append((p, None, False, False, ()))
            i += 1
    return segmentos, sorted(set(desconhecidos)), sorted(set(abreviados))


def _sugestoes(segmentos, limite, maximo):
    # Mantém as melhores K opções por comprimento, sem enumerar 2^N combinações.
    estados = {0: [('', [])]}
    for original, abrev, _, _, _ in segmentos:
        novos = {}
        for alternativas in estados.values():
            for parcial, trocas in alternativas:
                for termo in (original, abrev) if abrev else (original,):
                    nome = f'{parcial}_{termo}' if parcial else termo
                    if len(nome) > limite:
                        continue
                    alteracoes = trocas + ([(original, termo)] if termo != original else [])
                    novos.setdefault(len(nome), []).append((nome, alteracoes))
        estados = {}
        for tamanho, alternativas in novos.items():
            unicas = {}
            for nome, trocas in alternativas:
                if nome not in unicas or len(trocas) < len(unicas[nome]):
                    unicas[nome] = trocas
            estados[tamanho] = sorted(unicas.items(), key=lambda x: (len(x[1]), x[0]))[:maximo]
    opcoes = sorted((x for v in estados.values() for x in v), key=lambda x: (len(x[1]), -len(x[0]), x[0]))
    return [{'codigo': nome, 'tamanho': len(nome), 'substituicoes': [
        {'termo': a, 'abreviatura': b} for a, b in trocas]} for nome, trocas in opcoes[:maximo]]


def _comparar(segmentos, codigo):
    partes = codigo.split('_')
    estados = {0}
    for original, abrev, _, _, _ in segmentos:
        opcoes = [original]
        if abrev:
            opcoes.append(abrev)
        novos = set()
        for indice in estados:
            for forma in opcoes:
                tokens = forma.split('_')
                proximo = indice + len(tokens)
                if partes[indice:proximo] == tokens:
                    novos.add(proximo)
        estados = novos
    return len(partes) in estados


def _revisar_termo_classe(valor, mapa):
    """Reconhece apenas o termo imediatamente após um prefixo de coluna."""
    if not isinstance(valor, str):
        return valor, None, None
    partes = normalizar_nome(valor).split('_')
    if len(partes) < 2 or partes[0] not in PREFIXOS - {'tb', 'th', 'tl'}:
        return valor, None, None
    prefixo, termo = partes[:2]
    if termo not in mapa:
        return valor, None, None
    if prefixo not in mapa[termo]:
        return valor, termo, 'divergente'
    if len(partes) < 3 or not FORMATO.fullmatch('_'.join(partes)):
        return valor, termo, 'sem_complemento'
    return '_'.join([prefixo] + partes[2:]), termo, 'redundante'


def analisar_nomenclatura(nome, codigo, limite, glossario, maximo=5, termos_classe=None):
    """Devolve ocorrências e até K sugestões, sem inventar termos."""
    ocorrencias = []
    def add(regra, prop, gravidade, mensagem):
        ocorrencias.append(dict(regra=regra, propriedade=prop, gravidade=gravidade, mensagem=mensagem))
    for prop, valor, rotulo, regra in [('nome', nome, 'Name', 'AD022'), ('codigo', codigo, 'Code', 'AD023')]:
        if not isinstance(valor, str) or not valor.strip():
            if prop == 'nome':
                add(regra, prop, 'REQUER_ANALISE', 'Name ausente no catálogo.')
        elif not FORMATO.fullmatch(valor):
            add(regra, prop, 'NOTIFICACAO', f'{rotulo} deve usar minúsculas ASCII, dígitos e underscore, sem espaços ou acentos.')
    mapa = termos_classe or {}
    codigo_original = codigo
    nome, termo_nome, estado_nome = _revisar_termo_classe(nome, mapa)
    codigo, termo_codigo, estado_codigo = _revisar_termo_classe(codigo, mapa)
    for prop, termo, estado, corrigido in (
            ('nome', termo_nome, estado_nome, nome),
            ('codigo', termo_codigo, estado_codigo, codigo)):
        if estado == 'redundante':
            add('AD027', prop, 'NOTIFICACAO',
                f'Termo {termo} repete o significado do prefixo. Revisar a nomenclatura: {corrigido}.')
        elif estado == 'divergente':
            add('AD027', prop, 'REQUER_ANALISE',
                f'Termo {termo} sugere a classe {", ".join(mapa[termo])}; conferir o conceito e o Data Type antes de alterar o prefixo.')
        elif estado == 'sem_complemento':
            add('AD027', prop, 'REQUER_ANALISE',
                f'Termo {termo} repete a classe sem complemento seguro; revisar o conceito.')
    if (
        not isinstance(nome, str) or not nome.strip()
        or not isinstance(codigo, str) or not codigo.strip()
    ):
        return ocorrencias, [], 'Name ou Code ausente; não é possível comparar a correspondência semântica.'
    if glossario is None:
        add('AD025', 'nome_codigo', 'REQUER_ANALISE',
            'Glossário indisponível; não é possível confirmar a correspondência semântica entre Name e Code.')
        return ocorrencias, [], 'Glossário indisponível; nenhuma sugestão foi gerada.'
    completo = normalizar_nome(nome)
    if not FORMATO.fullmatch(completo):
        return ocorrencias, [], 'Name não pode ser normalizado com segurança.'
    segmentos, desconhecidos, abreviados = _segmentar(completo, glossario, termo_nome if estado_nome in ('divergente', 'sem_complemento') else None)
    desconhecidos_codigo, abreviacoes_rejeitadas = _analisar_codigo(
        codigo,
        glossario,
    )
    pendencias_vocabulario = []
    if desconhecidos:
        pendencias_vocabulario.append(
            'termos desconhecidos no Name: ' + ', '.join(desconhecidos)
        )
    if desconhecidos_codigo:
        pendencias_vocabulario.append(
            'termos desconhecidos no Code: '
            + ', '.join(desconhecidos_codigo)
        )
    if abreviacoes_rejeitadas:
        pendencias_vocabulario.append(
            'abreviações não autorizadas no Code: '
            + ', '.join(abreviacoes_rejeitadas)
        )
    if pendencias_vocabulario:
        add('AD026', 'nome_codigo', 'REQUER_ANALISE',
            '; '.join(pendencias_vocabulario) + '.')
    if abreviados:
        add('AD024', 'nome', 'NOTIFICACAO', 'Name contém possíveis abreviações: ' + ', '.join(abreviados) + '. Confirmar os termos por extenso.')
        return ocorrencias, [], 'Name possivelmente abreviado; confirmar o conceito completo antes de sugerir Code.'
    if any(e in ('divergente', 'sem_complemento') for e in (estado_nome, estado_codigo)):
        return ocorrencias, [], 'Confirmar o significado e a classe antes de sugerir Code.'
    if pendencias_vocabulario:
        return ocorrencias, [], 'Vocabulário insuficiente para comparar semântica; nenhuma sugestão foi gerada.'
    atual = normalizar_nome(codigo)
    partes_codigo = atual.split('_')
    if partes_codigo and partes_codigo[0] in PREFIXOS:
        partes_codigo = partes_codigo[1:]
    comparacao = _comparar(segmentos, '_'.join(partes_codigo))
    if not comparacao:
        add('AD025', 'nome_codigo', 'NOTIFICACAO',
            'Name e Code contêm termos conhecidos, mas não representam a mesma sequência semântica.')
    else:
        return ocorrencias, [], None
    precisa = len(completo) > limite or completo != atual or codigo_original != atual
    if not precisa:
        return ocorrencias, [], None
    if len(completo) <= limite:
        candidatos = [{'codigo': completo, 'tamanho': len(completo), 'substituicoes': []}]
    else:
        partes_nome = completo.split('_')
        prefixo = partes_nome[0] if partes_nome[0] in PREFIXOS else ''
        limite_termos = limite - len(prefixo) - 1 if prefixo else limite
        candidatos = _sugestoes(segmentos, limite_termos, maximo)
        if prefixo:
            for candidato in candidatos:
                candidato['codigo'] = f"{prefixo}_{candidato['codigo']}"
                candidato['tamanho'] = len(candidato['codigo'])
    candidatos = [c for c in candidatos if c['codigo'] != codigo_original]
    return ocorrencias, candidatos, None if candidatos else 'Nenhuma alternativa segura adicional dentro do limite com o glossário atual.'


def sugerir_codigo(codigo, limite, glossario):
    """Compatibilidade com chamadas antigas; prefira analisar_nomenclatura."""
    if not isinstance(codigo, str) or len(codigo) <= limite:
        return None
    _, opcoes, _ = analisar_nomenclatura(codigo, codigo, limite, glossario, 1)
    return opcoes[0] if opcoes else None
