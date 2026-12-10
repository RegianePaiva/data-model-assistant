"""Validação de governança do PDM, independente do estado do legado."""
import re
from .nomenclatura import analisar_nomenclatura
from .chaves import validar_chaves

ALIASES = {
    'smallint': 'int2', 'smallserial': 'int2', 'serial2': 'int2',
    'integer': 'int4', 'int': 'int4', 'serial': 'int4', 'serial4': 'int4',
    'bigint': 'int8', 'bigserial': 'int8', 'serial8': 'int8',
    'boolean': 'bool', 'character varying': 'varchar', 'character': 'char',
    'decimal': 'numeric', 'double precision': 'float8', 'real': 'float4',
    'float': 'float8', 'bpchar': 'char', 'postgis geometry': 'geometry',
    'timestamp without time zone': 'timestamp',
    'timestamp with time zone': 'timestamptz',
    'time without time zone': 'time', 'time with time zone': 'timetz',
}
TIPOS_NATIVOS = set(ALIASES.values()) | {
    'date', 'text', 'varchar', 'char', 'numeric', 'float4', 'float8',
    'bytea', 'uuid', 'json', 'jsonb', 'xml', 'interval', 'money', 'bit',
    'bit varying', 'varbit', 'inet', 'cidr', 'macaddr', 'macaddr8',
    'point', 'line', 'lseg', 'box', 'path', 'polygon', 'circle', 'oid',
    'tsvector', 'tsquery', 'name', 'citext', 'geometry', 'geography',
}


def normalizar_datatype(tipo):
    """Normaliza famílias de tipos para AD019, sem validar sintaxe SQL."""
    if not isinstance(tipo, str):
        return ''
    tipo = re.sub(r'\s+', ' ', tipo.strip().lower())
    if tipo.startswith('pg_catalog.'):
        tipo = tipo[len('pg_catalog.'):]

    # Arrays não são equivalentes ao tipo escalar.
    sufixo = ''
    while re.search(r'\[\s*\d*\s*\]$', tipo):
        tipo = re.sub(r'\s*\[\s*\d*\s*\]$', '', tipo).strip()
        sufixo += '[]'

    # FLOAT(p) precisa ser interpretado antes de remover a precisão.
    float_p = re.fullmatch(r'float\s*\(\s*(\d+)\s*\)', tipo)
    if float_p:
        precisao = int(float_p.group(1))
        if 1 <= precisao <= 24:
            return 'float4' + sufixo
        if 25 <= precisao <= 53:
            return 'float8' + sufixo
        return tipo + sufixo

    # PostGIS: o subtipo espacial e o SRID são validados separadamente.
    if re.fullmatch(r'(?:postgis )?(?:geometry|geography)\s*\(\s*[a-z][a-z0-9_]*\s*(?:,\s*[+-]?\d+\s*)?\)', tipo):
        return ('geography' if 'geography' in tipo.split('(')[0] else 'geometry') + sufixo

    # Comprimento e precisão não fazem parte da comparação de famílias.
    tipo = re.sub(r'\(\s*\d+(?:\s*,\s*[-+]?\d+)?\s*\)', '', tipo)
    tipo = re.sub(r'\s+', ' ', tipo).strip()
    return ALIASES.get(tipo, tipo) + sufixo


def _objetos(catalogo):
    for tabela in catalogo['tabelas']:
        codigo = tabela.get('codigo') or ''
        yield 'tabela', tabela, codigo
        for coluna in tabela['atributos']:
            yield 'coluna', coluna, f"{codigo}.{coluna.get('codigo') or ''}"


def _indexar(catalogo):
    indice, duplicados = {}, set()
    for tipo, obj, _ in _objetos(catalogo):
        identidade = obj.get('object_id')
        if not isinstance(identidade, str) or not identidade.strip():
            continue
        chave = (tipo, identidade.strip().lower())
        if chave in indice:
            duplicados.add(chave)
        indice[chave] = obj
    for chave in duplicados:
        del indice[chave]
    return indice, duplicados


def _valor(obj, prop):
    if prop not in obj:
        return None
    valor = obj[prop]
    if prop == 'comentario' and (valor is None or isinstance(valor, str)):
        return (valor or '').strip()
    return valor


def validar_governanca(catalogo_atual, catalogo_base, padroes, prefixos=None, glossario=None):
    """Aplica regras ao modelo inteiro; baseline serve apenas de contexto."""
    atuais = list(_objetos(catalogo_atual))
    indice_atual, duplicados_atual = _indexar(catalogo_atual)
    base, duplicados_base = _indexar(catalogo_base) if catalogo_base is not None else ({}, set())
    avisos = []
    if catalogo_base is not None and not (indice_atual.keys() & base.keys()):
        avisos.append('Sem ObjectIDs em comum: comparação desativada. Confira a linha de base.')
        catalogo_base = None
    if duplicados_atual or duplicados_base:
        avisos.append('ObjectIDs repetidos: origem indeterminada para os objetos afetados.')
    if catalogo_base is not None and any(not obj.get('object_id') for _, obj, _ in _objetos(catalogo_base)):
        avisos.append('Linha de base sem ObjectID em alguns objetos: novos objetos podem ter origem indeterminada.')
        base_incompleta = True
    else:
        base_incompleta = False
    prefixos = prefixos or {}
    mapa = prefixos.get('tipos_por_prefixo', {})
    if not isinstance(mapa, dict):
        raise ValueError('tipos_por_prefixo deve ser um objeto JSON.')
    permitidos = {}
    for prefixo, tipos in mapa.items():
        if not isinstance(tipos, list) or not tipos or any(not isinstance(t, str) or not t.strip() for t in tipos):
            raise ValueError(f'Lista de tipos inválida para o prefixo {prefixo}.')
        permitidos[prefixo.lower().rstrip('_')] = {normalizar_datatype(t) for t in tipos}
    if not permitidos:
        avisos.append('AD019 sem configuração de tipos: nenhuma coluna será validada por esta regra.')
    resultados = []
    sem_regra_tipo = {}
    totais_tipo = {'avaliadas': 0, 'sem_regra': 0, 'requer_analise': 0}
    novos = 0
    regras_comentario = padroes.get('comentario_obrigatorio', {})
    gravidades = padroes.get('gravidade_regras', {})
    maximo = padroes.get('nomenclatura', {}).get('maximo_sugestoes', 5)
    if type(maximo) is not int or not 1 <= maximo <= 20:
        raise ValueError('maximo_sugestoes deve ser inteiro entre 1 e 20.')

    for tipo, obj, caminho in atuais:
        identidade = obj.get('object_id')
        chave = (tipo, identidade.strip().lower()) if isinstance(identidade, str) and identidade.strip() else None
        anterior = base.get(chave)
        if catalogo_base is None:
            origem = 'NAO_COMPARADO'
        elif chave is None or chave in duplicados_atual or chave in duplicados_base:
            origem = 'INDETERMINADO'
        elif anterior is None:
            origem = 'INDETERMINADO' if base_incompleta else 'NOVO'
        else:
            origem = 'EXISTENTE'
        if origem == 'NOVO':
            novos += 1

        def registrar(regra, prop, gravidade, mensagem):
            contexto = origem
            if origem == 'EXISTENTE':
                if prop == 'nome_codigo':
                    contexto = ('INDETERMINADO' if any(p not in anterior or p not in obj for p in ('nome', 'codigo'))
                                else 'LEGADO' if all(_valor(anterior, p) == _valor(obj, p) for p in ('nome', 'codigo')) else 'ALTERADO')
                elif prop not in anterior or prop not in obj:
                    contexto = 'INDETERMINADO'
                else:
                    contexto = 'LEGADO' if _valor(anterior, prop) == _valor(obj, prop) else 'ALTERADO'
            if gravidade != 'REQUER_ANALISE':
                gravidade = gravidades.get(regra, gravidade)
                if gravidade not in ('ERRO', 'NOTIFICACAO', 'REQUER_ANALISE'):
                    raise ValueError(f'Gravidade inválida para {regra}: {gravidade}')
            resultados.append({'regra': regra, 'objeto': caminho, 'propriedade': prop,
                               'gravidade': gravidade, 'origem': contexto, 'mensagem': mensagem})

        codigo = obj.get('codigo')
        regra_tamanho = 'AD001' if tipo == 'tabela' else 'AD002'
        limite = padroes['limite_nome_tabela' if tipo == 'tabela' else 'limite_nome_coluna']
        inicio_nomenclatura = len(resultados)
        if not isinstance(codigo, str) or not codigo.strip():
            registrar(regra_tamanho, 'codigo', 'REQUER_ANALISE', 'Code ausente ou inválido no catálogo.')
        elif len(codigo) > limite:
            registrar(regra_tamanho, 'codigo', 'NOTIFICACAO', f'Code com {len(codigo)} caracteres; máximo: {limite}.')

        ocorrencias, sugestoes, observacao = analisar_nomenclatura(
            obj.get('nome'), codigo, limite, glossario, maximo,
            padroes.get('termos_de_classe', {}) if tipo == 'coluna' else None)
        for item in ocorrencias:
            registrar(item['regra'], item['propriedade'], item['gravidade'], item['mensagem'])
        # Agrupa somente AD027 iguais no mesmo objeto e com a mesma origem.
        agrupadas = {}
        unicas = []
        for item in resultados[inicio_nomenclatura:]:
            if item['regra'] != 'AD027':
                unicas.append(item)
                continue
            chave_grupo = (item['gravidade'], item['origem'], item['mensagem'])
            anterior_grupo = agrupadas.get(chave_grupo)
            if anterior_grupo is None:
                agrupadas[chave_grupo] = item
                unicas.append(item)
            else:
                anterior_grupo['propriedade'] += ', ' + item['propriedade']
        resultados[inicio_nomenclatura:] = unicas
        # Apresenta as alternativas uma única vez por objeto.
        novos_resultados = resultados[inicio_nomenclatura:]
        alvo = next((r for r in novos_resultados if r['regra'] in (regra_tamanho, 'AD023', 'AD025', 'AD024', 'AD027')), None)
        if alvo is not None and glossario is not None:
            if sugestoes:
                alvo['sugestoes'] = sugestoes
            elif observacao:
                alvo['observacao_sugestao'] = observacao

        if regras_comentario.get(tipo, True):
            regra = 'AD010' if tipo == 'tabela' else 'AD014'
            if 'comentario' not in obj or (obj['comentario'] is not None and not isinstance(obj['comentario'], str)):
                registrar(regra, 'comentario', 'REQUER_ANALISE', 'Propriedade Comment não disponível no catálogo.')
            elif not (obj['comentario'] or '').strip():
                registrar(regra, 'comentario', 'NOTIFICACAO', 'Comentário obrigatório não preenchido.')

        if tipo == 'tabela':
            pk = obj.get('chave_primaria')
            if isinstance(pk, dict) and pk.get('situacao') == 'nao_declarada':
                registrar('AD005', 'chave_primaria', 'ERRO', 'Tabela sem chave primária declarada.')
            elif not isinstance(pk, dict) or pk.get('situacao') != 'identificada' or not pk.get('atributos'):
                registrar('AD005', 'chave_primaria', 'REQUER_ANALISE', 'PK não pôde ser confirmada pelo interpretador.')
            continue

        prefixo = codigo.lower().split('_', 1)[0] if isinstance(codigo, str) and '_' in codigo else '(sem prefixo)'
        if prefixo not in permitidos:
            totais_tipo['sem_regra'] += 1
            sem_regra_tipo[prefixo] = sem_regra_tipo.get(prefixo, 0) + 1
            continue
        bruto = obj.get('tipo')
        datatype = normalizar_datatype(bruto)
        tipos = permitidos[prefixo]
        if not datatype:
            totais_tipo['requer_analise'] += 1
            registrar('AD019', 'tipo', 'REQUER_ANALISE', 'Data Type não disponível no catálogo.')
        elif datatype in tipos:
            totais_tipo['avaliadas'] += 1
        elif datatype.replace('[]', '') not in TIPOS_NATIVOS:
            totais_tipo['requer_analise'] += 1
            registrar('AD019', 'tipo', 'REQUER_ANALISE', f'Tipo {bruto} não reconhecido (pode ser domínio ou tipo personalizado).')
        else:
            totais_tipo['avaliadas'] += 1
            registrar('AD019', 'tipo', 'ERRO', f'Prefixo {prefixo}_ com Data Type {bruto}; esperado: {", ".join(sorted(tipos))}.')

    resultados.extend(validar_chaves(catalogo_atual, padroes, normalizar_datatype, TIPOS_NATIVOS))

    return {'objetos_analisados': len(atuais), 'objetos_novos': novos if catalogo_base is not None else None,
            'resultados': resultados, 'avisos': avisos, 'cobertura_datatype': totais_tipo,
            'prefixos_sem_regra': sem_regra_tipo}
