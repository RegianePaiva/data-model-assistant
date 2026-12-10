"""Validação de governança do PDM, independente do estado do legado."""
import re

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


def validar_governanca(catalogo_atual, catalogo_base, padroes, prefixos=None):
    """Aplica regras ao modelo inteiro; baseline serve apenas de contexto."""
    atuais = list(_objetos(catalogo_atual))
    indice_atual, duplicados_atual = _indexar(catalogo_atual)
    base, duplicados_base = _indexar(catalogo_base) if catalogo_base is not None else ({}, set())
    avisos = []
    if catalogo_base is not None and not (indice_atual.keys() & base.keys()):