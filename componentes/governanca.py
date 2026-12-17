"""Validação de governança do PDM, independente do estado do legado."""
import re
from collections.abc import Iterable
from .escopo import dados_owner, owner_em_elaboracao, owners_em_elaboracao_configurados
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
        yield 'tabela', tabela, codigo, tabela
        for coluna in tabela['atributos']:
            yield 'coluna', coluna, f"{codigo}.{coluna.get('codigo') or ''}", tabela


def _indexar(catalogo):
    indice, duplicados = {}, set()
    for tipo, obj, _, _ in _objetos(catalogo):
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


def _validar_prefixos_nome_codigo(nome, codigo, prefixos):
    violacoes = []
    identificados = {}
    for propriedade, valor in (('Name', nome), ('Code', codigo)):
        if not isinstance(valor, str) or not valor.strip():
            continue
        prefixo = next(
            (item for item in prefixos if valor.startswith(item)),
            None,
        )
        if prefixo is None:
            violacoes.append(
                f'{propriedade} não inicia com prefixo permitido '
                f'({", ".join(prefixos)}).'
            )
        else:
            identificados[propriedade] = prefixo
    if (
        len(identificados) == 2
        and identificados['Name'] != identificados['Code']
    ):
        violacoes.append('Name e Code usam prefixos técnicos diferentes.')
    return ' '.join(violacoes)


def validar_consistencia_prefixos(padroes, prefixos):
    """Garante que prefixos de colunas e regras por tipo usem o mesmo conjunto."""
    permitidos = padroes.get('prefixos_coluna')
    tipos_por_prefixo = prefixos.get('tipos_por_prefixo')
    if not isinstance(permitidos, list) or not isinstance(tipos_por_prefixo, dict):
        raise ValueError(
            'Configuração de prefixos inválida: esperado prefixos_coluna e '
            'tipos_por_prefixo.'
        )

    def normalizar(valores, origem):
        resultado = set()
        for valor in valores:
            if not isinstance(valor, str) or not valor.strip():
                raise ValueError(f'Prefixo inválido em {origem}: {valor!r}.')
            resultado.add(valor.strip().casefold().rstrip('_'))
        return resultado

    prefixos_regras = normalizar(permitidos, 'padroes.json')
    prefixos_tipos = normalizar(tipos_por_prefixo, 'config_local/prefixos.json')
    if prefixos_regras != prefixos_tipos:
        faltantes = sorted(prefixos_tipos - prefixos_regras)
        sem_tipos = sorted(prefixos_regras - prefixos_tipos)
        detalhes = []
        if faltantes:
            detalhes.append(f'ausentes em padroes.json: {", ".join(faltantes)}')
        if sem_tipos:
            detalhes.append(
                'sem tipos em config_local/prefixos.json: '
                + ', '.join(sem_tipos)
            )
        raise ValueError('Prefixos inconsistentes: ' + '; '.join(detalhes) + '.')


def _eh_transaction_id(obj):
    return any(
        isinstance(obj.get(chave), str)
        and obj[chave].strip().casefold() == 'transaction_id'
        for chave in ('nome', 'codigo')
    )


def _validar_transaction_id(obj, tabela, configuracao):
    if not isinstance(configuracao, dict):
        raise ValueError('auditoria.transaction_id deve ser um objeto.')
    tabela_permitida = configuracao.get('tabela')
    schemas = configuracao.get('schemas_auditoria')
    tipo_esperado = normalizar_datatype(configuracao.get('tipo'))
    if (
        not isinstance(tabela_permitida, str)
        or not tabela_permitida.strip()
        or not isinstance(schemas, list)
        or not schemas
        or any(not isinstance(schema, str) or not schema.strip() for schema in schemas)
        or tipo_esperado != 'uuid'
    ):
        raise ValueError(
            'Configuração de auditoria.transaction_id inválida; tabela, '
            'schemas_auditoria e tipo UUID são obrigatórios.'
        )

    problemas = []
    if any(
        not isinstance(obj.get(chave), str)
        or obj[chave].strip() != 'transaction_id'
        for chave in ('nome', 'codigo')
    ):
        problemas.append('Name e Code devem ser exatamente transaction_id em minúsculas')
    if (tabela.get('codigo') or '').strip().casefold() != tabela_permitida.casefold():
        problemas.append(f'tabela fora da exceção (esperado {tabela_permitida})')
    schema = tabela.get('schema') or dados_owner(tabela).get('codigo')
    schemas_permitidos = {item.strip().casefold() for item in schemas}
    if not isinstance(schema, str) or schema.strip().casefold() not in schemas_permitidos:
        problemas.append('schema fora dos schemas de auditoria configurados')
    encontrado = normalizar_datatype(obj.get('tipo'))
    if encontrado != tipo_esperado:
        problemas.append(
            f'tipo {obj.get("tipo") or "não informado"}; esperado UUID'
        )
    return problemas


def _contextualizar_ocorrencias(resultados, catalogo, permitidos):
    objetos_por_id = {}
    tabelas_por_id = {}
    tabelas_por_codigo = {}
    for tipo, obj, _, tabela in _objetos(catalogo):
        object_id = obj.get('object_id')
        if isinstance(object_id, str) and object_id.strip():
            objetos_por_id.setdefault(
                object_id.strip().casefold(),
                (tipo, obj, tabela),
            )
        if tipo == 'tabela':
            if obj.get('id_objeto'):
                tabelas_por_id[obj['id_objeto']] = obj
            if obj.get('codigo'):
                tabelas_por_codigo[obj['codigo'].casefold()] = obj
    referencias_por_id = {
        rel.get('object_id', '').strip().casefold(): rel
        for rel in catalogo.get('relacionamentos', [])
        if isinstance(rel.get('object_id'), str) and rel.get('object_id').strip()
    }

    for item in resultados:
        modelo = catalogo.get('arquivo_origem') or catalogo.get('model_name') or ''
        schema = tabela_codigo = coluna_codigo = tipo_encontrado = None
        tipo_esperado = None
        identity = item.get('object_id')
        key = identity.strip().casefold() if isinstance(identity, str) else ''
        contexto = objetos_por_id.get(key)
        if contexto:
            tipo_objeto, objeto, tabela = contexto
            schema = tabela.get('schema')
            tabela_codigo = tabela.get('codigo')
            if tipo_objeto == 'coluna':
                coluna_codigo = objeto.get('codigo')
                tipo_encontrado = objeto.get('tipo')
                prefixo = (
                    coluna_codigo.casefold().split('_', 1)[0]
                    if isinstance(coluna_codigo, str) and '_' in coluna_codigo
                    else ''
                )
                tipo_esperado = sorted(permitidos.get(prefixo, [])) or None
        elif key in referencias_por_id:
            referencia = referencias_por_id[key]
            tabela_filha = tabelas_por_id.get(
                referencia.get('id_tabela_filha', '')
            )
            tabela_pai = tabelas_por_id.get(
                referencia.get('id_tabela_pai', '')
            )
            tabela = tabela_filha or tabela_pai
            if tabela:
                schema = tabela.get('schema')
                tabela_codigo = tabela.get('codigo')
            joins = referencia.get('atributos', [])
            colunas_filhas = [join.get('atributo_filha') for join in joins]
            colunas_pais = [join.get('atributo_pai') for join in joins]
            coluna_codigo = (
                colunas_filhas[0]
                if len(colunas_filhas) == 1
                else colunas_filhas or None
            )
            colunas_filha_por_codigo = {
                coluna.get('codigo'): coluna
                for coluna in (tabela_filha or {}).get('atributos', [])
            }
            colunas_pai_por_codigo = {
                coluna.get('codigo'): coluna
                for coluna in (tabela_pai or {}).get('atributos', [])
            }
            tipos_filhas = [
                colunas_filha_por_codigo[nome].get('tipo')
                for nome in colunas_filhas
                if nome in colunas_filha_por_codigo
            ]
            tipos_pais = [
                colunas_pai_por_codigo[nome].get('tipo')
                for nome in colunas_pais
                if nome in colunas_pai_por_codigo
            ]
            tipo_encontrado = (
                tipos_filhas[0] if len(tipos_filhas) == 1 else tipos_filhas or None
            )
            tipo_esperado = (
                tipos_pais[0] if len(tipos_pais) == 1 else tipos_pais or None
            )
        elif isinstance(item.get('objeto'), str) and item['objeto'].endswith('.PK'):
            nome_tabela = item['objeto'][:-3].casefold()
            tabela = tabelas_por_codigo.get(nome_tabela)
            if tabela:
                schema = tabela.get('schema')
                tabela_codigo = tabela.get('codigo')

        if item.get('regra') == 'AD028':
            tipo_esperado = ['uuid']
        item.update({
            'modelo': modelo,
            'schema': schema,
            'tabela': tabela_codigo,
            'coluna': coluna_codigo,
            'tipo_encontrado': tipo_encontrado,
            'tipo_esperado': tipo_esperado,
        })


def _valor(obj, prop):
    if prop not in obj:
        return None
    valor = obj[prop]
    if prop == 'comentario' and (valor is None or isinstance(valor, str)):
        return (valor or '').strip()
    return valor


def validar_governanca(
    catalogo_atual,
    catalogo_base,
    padroes,
    prefixos=None,
    glossario=None,
    owners_em_elaboracao: Iterable[str] | None = None,
):
    """Aplica regras ao modelo inteiro; baseline serve apenas de contexto."""
    owners_configurados = owners_em_elaboracao_configurados(owners_em_elaboracao)
    atuais = list(_objetos(catalogo_atual))
    indice_atual, duplicados_atual = _indexar(catalogo_atual)
    base, duplicados_base = _indexar(catalogo_base) if catalogo_base is not None else ({}, set())
    avisos = []
    if catalogo_base is not None and not (indice_atual.keys() & base.keys()):
        avisos.append('Sem ObjectIDs em comum: comparação desativada. Confira a linha de base.')
        catalogo_base = None
    if duplicados_atual or duplicados_base:
        avisos.append('ObjectIDs repetidos: origem indeterminada para os objetos afetados.')
    if catalogo_base is not None and any(not obj.get('object_id') for _, obj, _, _ in _objetos(catalogo_base)):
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
    sem_regra_tipo_em_elaboracao = {}
    totais_tipo = {'avaliadas': 0, 'sem_regra': 0, 'requer_analise': 0}
    totais_tipo_em_elaboracao = {'avaliadas': 0, 'sem_regra': 0, 'requer_analise': 0}
    novos = 0
    novos_em_elaboracao = 0
    regras_comentario = padroes.get('comentario_obrigatorio', {})
    gravidades = padroes.get('gravidade_regras', {})
    maximo = padroes.get('nomenclatura', {}).get('maximo_sugestoes', 5)
    if type(maximo) is not int or not 1 <= maximo <= 20:
        raise ValueError('maximo_sugestoes deve ser inteiro entre 1 e 20.')
    prefixos_nome_codigo = {}
    for tipo, chave in (
        ('tabela', 'prefixos_tabela'),
        ('coluna', 'prefixos_coluna'),
    ):
        valores = padroes.get(chave, [])
        if (
            not isinstance(valores, list)
            or not valores
            or any(not isinstance(prefixo, str) or not prefixo for prefixo in valores)
        ):
            raise ValueError(f'{chave} deve ser uma lista de prefixos válidos.')
        prefixos_nome_codigo[tipo] = tuple(valores)
    excecao_transaction_id = padroes.get('auditoria', {}).get(
        'transaction_id'
    )

    for tipo, obj, caminho, tabela_contexto in atuais:
        em_elaboracao = owner_em_elaboracao(tabela_contexto, owners_configurados)
        owner = dados_owner(tabela_contexto)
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
            if em_elaboracao:
                novos_em_elaboracao += 1
            else:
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
                               'gravidade': gravidade, 'origem': contexto, 'mensagem': mensagem,
                               'object_id': obj.get('object_id'),
                               'owner_object_id': owner.get('object_id'),
                               'owner_codigo': owner.get('codigo'),
                               'em_elaboracao': em_elaboracao})

        codigo = obj.get('codigo')
        regra_tamanho = 'AD001' if tipo == 'tabela' else 'AD002'
        limite = padroes['limite_nome_tabela' if tipo == 'tabela' else 'limite_nome_coluna']
        transaction_id = tipo == 'coluna' and _eh_transaction_id(obj)
        if transaction_id:
            problemas_transaction_id = _validar_transaction_id(
                obj,
                tabela_contexto,
                excecao_transaction_id,
            )
            if problemas_transaction_id:
                registrar(
                    'AD028',
                    'transaction_id',
                    'ERRO',
                    '; '.join(problemas_transaction_id) + '.',
                )
        else:
            problema_prefixos = _validar_prefixos_nome_codigo(
                obj.get('nome'),
                codigo,
                prefixos_nome_codigo[tipo],
            )
            if problema_prefixos:
                regra_prefixo = 'AD003' if tipo == 'tabela' else 'AD004'
                registrar(
                    regra_prefixo,
                    'prefixo',
                    'ERRO',
                    problema_prefixos,
                )
        inicio_nomenclatura = len(resultados)
        if not isinstance(codigo, str) or not codigo.strip():
            registrar(regra_tamanho, 'codigo', 'REQUER_ANALISE', 'Code ausente ou inválido no catálogo.')
        elif len(codigo) > limite:
            registrar(regra_tamanho, 'codigo', 'NOTIFICACAO', f'Code com {len(codigo)} caracteres; máximo: {limite}.')

        if transaction_id:
            ocorrencias, sugestoes, observacao = [], [], None
        else:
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

        if transaction_id:
            continue

        prefixo = codigo.lower().split('_', 1)[0] if isinstance(codigo, str) and '_' in codigo else '(sem prefixo)'
        totais_coluna = (
            totais_tipo_em_elaboracao if em_elaboracao else totais_tipo
        )
        prefixos_sem_regra = (
            sem_regra_tipo_em_elaboracao if em_elaboracao else sem_regra_tipo
        )
        if prefixo not in permitidos:
            totais_coluna['sem_regra'] += 1
            prefixos_sem_regra[prefixo] = prefixos_sem_regra.get(prefixo, 0) + 1
            continue
        bruto = obj.get('tipo')
        datatype = normalizar_datatype(bruto)
        tipos = permitidos[prefixo]
        if not datatype:
            totais_coluna['requer_analise'] += 1
            registrar('AD019', 'tipo', 'REQUER_ANALISE', 'Data Type não disponível no catálogo.')
        elif datatype in tipos:
            totais_coluna['avaliadas'] += 1
        elif datatype.replace('[]', '') not in TIPOS_NATIVOS:
            totais_coluna['requer_analise'] += 1
            registrar('AD019', 'tipo', 'REQUER_ANALISE', f'Tipo {bruto} não reconhecido (pode ser domínio ou tipo personalizado).')
        else:
            totais_coluna['avaliadas'] += 1
            tipos_inteiros = {'int2', 'int4', 'int8'}
            esperado = sorted(tipos)
            mesma_forma = {
                tipo.rstrip('[]')
                for tipo in tipos
                if tipo.count('[]') == datatype.count('[]')
            }
            if (
                datatype.rstrip('[]') in tipos_inteiros
                and tipos_inteiros.intersection(mesma_forma)
            ):
                mensagem = (
                    f'Divergência de capacidade inteira: encontrado '
                    f'{datatype.upper()}; esperado: '
                    f'{", ".join(tipo.upper() for tipo in esperado)}.'
                )
            else:
                mensagem = (
                    f'Incompatibilidade de família de tipos: encontrado '
                    f'{datatype}; esperado: {", ".join(esperado)}.'
                )
            registrar('AD019', 'tipo', 'ERRO', mensagem)

    resultados.extend(
        validar_chaves(
            catalogo_atual,
            padroes,
            normalizar_datatype,
            TIPOS_NATIVOS,
            owners_configurados,
        )
    )

    cobertura_auditoria = _cobertura_auditoria(
        catalogo_atual,
        padroes,
        owners_configurados,
    )
    for pendencia in cobertura_auditoria['resultados']:
        resultados.append({
            'regra': 'AD007',
            'objeto': pendencia.get('tabela') or '',
            'propriedade': 'atributos_obrigatorios',
            'gravidade': 'ERRO',
            'origem': 'ATUAL',
            'mensagem': (
                'Atributos obrigatórios de auditoria ausentes: '
                + ', '.join(pendencia['atributos_ausentes'])
            ),
            'object_id': pendencia.get('object_id'),
            'owner_object_id': pendencia.get('owner_object_id'),
            'owner_codigo': pendencia.get('owner_codigo'),
            'em_elaboracao': False,
        })
    _contextualizar_ocorrencias(resultados, catalogo_atual, permitidos)
    resultados_em_elaboracao = [
        resultado for resultado in resultados if resultado.get('em_elaboracao')
    ]
    estruturas_em_elaboracao = _inventariar_estruturas_em_elaboracao(
        catalogo_atual,
        owners_configurados,
    )

    return {'objetos_analisados': sum(
                not owner_em_elaboracao(tabela, owners_configurados)
                for _, _, _, tabela in atuais
            ),
            'objetos_em_elaboracao_analisados': sum(
                owner_em_elaboracao(tabela, owners_configurados)
                for _, _, _, tabela in atuais
            ),
            'objetos_novos': novos if catalogo_base is not None else None,
            'objetos_novos_em_elaboracao': (
                novos_em_elaboracao if catalogo_base is not None else None
            ),
            'resultados': resultados, 'avisos': avisos, 'cobertura_datatype': totais_tipo,
            'resultados_em_elaboracao': resultados_em_elaboracao,
            'estruturas_em_elaboracao': estruturas_em_elaboracao,
            'cobertura_datatype_em_elaboracao': totais_tipo_em_elaboracao,
            'prefixos_sem_regra': sem_regra_tipo,
            'prefixos_sem_regra_em_elaboracao': sem_regra_tipo_em_elaboracao,
            'cobertura_auditoria': cobertura_auditoria}


def _cobertura_auditoria(catalogo, padroes, owners_configurados):
    regras = padroes.get('auditoria', {})
    obrigatorios = [
        atributo.casefold()
        for atributo in regras.get('atributos_obrigatorios', [])
        if isinstance(atributo, str)
    ]
    cobertura = {
        'habilitada': bool(regras.get('habilitada', False)),
        'tabelas_consolidadas': 0,
        'conformes': 0,
        'pendentes': 0,
        'tabelas_em_elaboracao_excluidas': 0,
        'resultados': [],
    }
    if not cobertura['habilitada']:
        return cobertura
    for tabela in catalogo.get('tabelas', []):
        if owner_em_elaboracao(tabela, owners_configurados):
            cobertura['tabelas_em_elaboracao_excluidas'] += 1
            continue
        cobertura['tabelas_consolidadas'] += 1
        presentes = {
            coluna.get('codigo', '').casefold()
            for coluna in tabela.get('atributos', [])
            if isinstance(coluna.get('codigo'), str)
        }
        ausentes = [atributo for atributo in obrigatorios if atributo not in presentes]
        if ausentes:
            cobertura['pendentes'] += 1
            cobertura['resultados'].append({
                'object_id': tabela.get('object_id'),
                'tabela': tabela.get('codigo'),
                'owner_object_id': dados_owner(tabela).get('object_id'),
                'owner_codigo': dados_owner(tabela).get('codigo'),
                'atributos_ausentes': ausentes,
            })
        else:
            cobertura['conformes'] += 1
    return cobertura


def _inventariar_estruturas_em_elaboracao(catalogo, owners_configurados):
    estruturas = []
    for tabela in catalogo.get('tabelas', []):
        if not owner_em_elaboracao(tabela, owners_configurados):
            continue
        owner = dados_owner(tabela)
        estruturas.append({
            'tipo': 'TABELA',
            'object_id': tabela.get('object_id'),
            'owner_object_id': owner.get('object_id'),
            'owner_codigo': owner.get('codigo'),
            'schema': tabela.get('schema'),
            'tabela': tabela.get('codigo'),
            'objeto': tabela.get('codigo'),
            'status': 'EM_ELABORACAO',
        })
        for coluna in tabela.get('atributos', []):
            estruturas.append({
                'tipo': 'COLUNA',
                'object_id': coluna.get('object_id'),
                'owner_object_id': owner.get('object_id'),
                'owner_codigo': owner.get('codigo'),
                'schema': tabela.get('schema'),
                'tabela': tabela.get('codigo'),
                'objeto': coluna.get('codigo'),
                'tipo_dado': coluna.get('tipo'),
                'comentario': coluna.get('comentario'),
                'status': 'EM_ELABORACAO',
            })
    return estruturas
