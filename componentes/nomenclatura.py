"""Validação de Name e Code com vocabulário local; não altera o PDM."""
import re
import unicodedata

FORMATO = re.compile(r'[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z')
PREFIXOS = set('tb th tl id nm dt ts qt fl in nu pc md sg sq tx vl cd cg dd ds hr'.split())


def normalizar_nome(valor):
    sem_acento = ''.join(c for c in unicodedata.normalize('NFD', valor)
                         if not unicodedata.combining(c))
    return re.sub(r'\s+', '_', sem_acento.lower().strip())


def _segmentar(nome, glossario, termo_tecnico=None):
    termos = glossario.get('termos', {})
    if not isinstance(termos, dict):
        raise ValueError('O glossário deve conter um objeto termos.')
    indice = {}
    siglas = set()
    abreviacoes = {}
    for termo, dados in termos.items():
        tokens = termo.lower().split('_')
        indice.setdefault(tokens[0], []).append((tokens, dados))
        abrev = dados.get('abreviatura')
        if isinstance(abrev, str):
            abrev = abrev.lower()
            if dados.get('tipo') == 'SIGLA':
                siglas.add(abrev)
            elif abrev != termo.lower() and dados.get('situacao') == 'definida_na_planilha':
                abreviacoes.setdefault(abrev, []).append(termo.lower())
        for rejeitada in dados.get('rejeitadas_documento_anterior', []) + dados.get('rejeitadas', []):
            abreviacoes.setdefault(rejeitada.lower(), []).append(termo.lower())
    for entradas in indice.values():
        entradas.sort(key=lambda x: -len(x[0]))
    partes = nome.split('_')
    segmentos, desconhecidos, abreviados = [], [], []
    i = 0
    while i < len(partes):
        p = partes[i]
        if i == 0 and p in PREFIXOS:
            segmentos.append((p, None, False, False, ()))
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
                    or not FORMATO.fullmatch(abrev.lower()) or len(abrev) >= len(original)):
                abrev = None
            else:
                abrev = abrev.lower()
            rejeitadas = tuple(a.lower() for a in dados.get('rejeitadas_documento_anterior', []) + dados.get('rejeitadas', []))
            segmentos.append((original, abrev, dados.get('tipo') == 'SIGLA', pendente, rejeitadas))
            i += len(tokens)
            continue
        resto = '_'.join(partes[i:])
        abreviada = next((a for a in sorted(abreviacoes, key=lambda a: (-len(a), a))
                          if (resto == a or resto.startswith(a + '_')) and a not in siglas), None)
        if abreviada:
            abreviados.append(abreviada)
            segmentos.append((abreviada, None, False, True, ()))
            i += len(abreviada.split('_'))
        else:
            if p not in siglas and not p.isdigit():
                desconhecidos.append(p)
            segmentos.append((p, None, p in siglas, False, ()))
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
    estados = {0: ([], [])}
    for original, abrev, sigla, pendente, rejeitadas in segmentos:
        opcoes = [(original, None, False)]
        if abrev:
            opcoes.append((abrev, None, not sigla))
        if not pendente:
            opcoes += [(r, (original, r), False) for r in rejeitadas]
        novos = {}
        for i, (rejeicoes, reducoes) in estados.items():
            for forma, rejeicao, reducao in opcoes:
                tokens = forma.split('_')
                j = i + len(tokens)
                if partes[i:j] == tokens:
                    candidato = (rejeicoes + ([rejeicao] if rejeicao else []), reducoes + ([original] if reducao else []))
                    if j not in novos or len(candidato[0]) < len(novos[j][0]):
                        novos[j] = candidato
        estados = novos
    return estados.get(len(partes))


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
    nome_original, codigo_original = nome, codigo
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
    if glossario is None or not isinstance(nome, str) or not nome.strip():
        return ocorrencias, [], 'Name ou glossário indisponível; não é seguro reconstruir o Code.'
    completo = normalizar_nome(nome)
    if not FORMATO.fullmatch(completo):
        return ocorrencias, [], 'Name não pode ser normalizado com segurança.'
    segmentos, desconhecidos, abreviados = _segmentar(completo, glossario, termo_nome if estado_nome in ('divergente', 'sem_complemento') else None)
    if desconhecidos:
        add('AD026', 'nome', 'REQUER_ANALISE', 'Termos não cadastrados: ' + ', '.join(desconhecidos) + '.')
    if abreviados:
        add('AD024', 'nome', 'NOTIFICACAO', 'Name contém possíveis abreviações: ' + ', '.join(abreviados) + '. Confirmar os termos por extenso.')
        return ocorrencias, [], 'Name possivelmente abreviado; confirmar o conceito completo antes de sugerir Code.'
    if any(e in ('divergente', 'sem_complemento') for e in (estado_nome, estado_codigo)):
        return ocorrencias, [], 'Confirmar o significado e a classe antes de sugerir Code.'
    atual = normalizar_nome(codigo) if isinstance(codigo, str) else ''
    comparacao = _comparar(segmentos, atual)
    if comparacao is None:
        pendente = any(s[3] for s in segmentos)
        gravidade = 'REQUER_ANALISE' if pendente or desconhecidos else 'NOTIFICACAO'
        add('AD025', 'nome_codigo', gravidade, 'Code não corresponde ao Name pelas formas reconhecidas no glossário; verificar truncamento, abreviação ou divergência de conceito.')
    else:
        rejeicoes, reducoes = comparacao
        if rejeicoes:
            add('AD025', 'nome_codigo', 'NOTIFICACAO', 'Abreviações rejeitadas para o conceito: ' + ', '.join(f'{r} ({o})' for o,r in rejeicoes) + '.')
        if reducoes and len(completo) <= limite:
            add('AD025', 'nome_codigo', 'NOTIFICACAO', 'Name completo cabe no limite; verificar abreviação desnecessária ou exceção autorizada.')
    precisa = len(completo) > limite or completo != atual or codigo_original != atual
    if not precisa:
        return ocorrencias, [], None
    if len(completo) <= limite:
        if comparacao is not None and not any(comparacao) and codigo_original == atual:
            return ocorrencias, [], None
        candidatos = [{'codigo': completo, 'tamanho': len(completo), 'substituicoes': []}]
    else:
        candidatos = _sugestoes(segmentos, limite, maximo)
    candidatos = [c for c in candidatos if c['codigo'] != codigo_original]
    return ocorrencias, candidatos, None if candidatos else 'Nenhuma alternativa segura adicional dentro do limite com o glossário atual.'


def sugerir_codigo(codigo, limite, glossario):
    """Compatibilidade com chamadas antigas; prefira analisar_nomenclatura."""
    if not isinstance(codigo, str) or len(codigo) <= limite:
        return None
    _, opcoes, _ = analisar_nomenclatura(codigo, codigo, limite, glossario, 1)
    return opcoes[0] if opcoes else None
