"""Valida chaves declaradas no catálogo PDM, sem inferir réplicas."""
import re
from collections.abc import Iterable
from .escopo import dados_owner, owner_em_elaboracao, owners_em_elaboracao_configurados


def validar_chaves(
    catalogo,
    padroes,
    normalizar,
    tipos_nativos,
    owners_em_elaboracao: Iterable[str] | None = None,
):
    owners_configurados = owners_em_elaboracao_configurados(owners_em_elaboracao)
    resultados = []
    config = padroes.get('chaves', {})
    limite = config.get('limite_caracteres', 30)
    gravidades = padroes.get('gravidade_regras', {})
    tabelas = catalogo['tabelas']

    def registrar(
        regra,
        objeto,
        propriedade,
        gravidade,
        mensagem,
        contexto=None,
        em_elaboracao=None,
        object_id=None,
    ):
        if gravidade != 'REQUER_ANALISE':
            gravidade = gravidades.get(regra, gravidade)
        if gravidade not in ('ERRO', 'NOTIFICACAO', 'REQUER_ANALISE'):
            raise ValueError(f'Gravidade inválida para {regra}: {gravidade}')
        contexto = contexto or {}
        owner = dados_owner(contexto)
        resultados.append(dict(
            regra=regra,
            objeto=objeto,
            propriedade=propriedade,
            gravidade=gravidade,
            origem='NAO_COMPARADO',
            mensagem=mensagem,
            object_id=object_id,
            owner_object_id=owner.get('object_id'),
            owner_codigo=owner.get('codigo'),
            em_elaboracao=(
                owner_em_elaboracao(contexto, owners_configurados)
                if em_elaboracao is None
                else em_elaboracao
            ),
        ))

    def nomes(obj, caminho, tipo, contexto, em_elaboracao):
        igualdade, formato = ('AD015', 'AD016') if tipo == 'pk' else ('AD017', 'AD018')
        propriedades = ('nome', 'codigo', 'constraint_' + tipo)
        presentes = {p: obj[p] for p in propriedades if isinstance(obj.get(p), str) and obj[p].strip()}
        padrao = r'pk_[a-z0-9]+(?:_[a-z0-9]+)*' if tipo == 'pk' else r'fk[0-9]{2,}_[a-z0-9]+(?:_[a-z0-9]+)*'
        por_valor = {}
        for prop, valor in presentes.items():
            por_valor.setdefault(valor, []).append(prop)
        for valor, props in por_valor.items():
            if not re.fullmatch(padrao, valor) or len(valor) > limite or (tipo == 'fk' and int(valor[2:].split('_')[0]) == 0):
                prop = ', '.join(props)
                registrar(formato, caminho, prop, 'NOTIFICACAO',
                          f'{prop}: {valor}; esperado ' + ('pk_...' if tipo == 'pk' else 'fk01_... (sequencial positivo)') + f', até {limite} caracteres em minúsculas.',
                          contexto, em_elaboracao, obj.get('object_id'))
        if len(set(presentes.values())) > 1:
            registrar(igualdade, caminho, 'nome_codigo_constraint', 'NOTIFICACAO',
                      'Name, Code e Constraint Name devem ser iguais; valores disponíveis divergem.',
                      contexto, em_elaboracao, obj.get('object_id'))
        if len(presentes) < 3:
            registrar(igualdade, caminho, 'nome_codigo_constraint', 'REQUER_ANALISE',
                      'Propriedades indisponíveis: ' + ', '.join(p for p in propriedades if p not in presentes) + '. O nome efetivo da constraint pode ser gerado pelo PowerDesigner.',
                      contexto, em_elaboracao, obj.get('object_id'))

    def unico(itens, propriedade, valor):
        if not valor:
            return None
        encontrados = [i for i in itens if i.get(propriedade) == valor]
        return encontrados[0] if len(encontrados) == 1 else None

    def localizar(itens, rel, id_prop, nome_prop):
        if id_prop in rel:
            return unico(itens, 'id_objeto', rel[id_prop])
        return unico(itens, 'codigo', rel.get(nome_prop))

    def conhecido(tipo):
        return bool(tipo) and tipo.replace('[]', '') in tipos_nativos

    for tabela in tabelas:
        pk = tabela.get('chave_primaria')
        if not isinstance(pk, dict) or pk.get('situacao') == 'nao_declarada':
            continue  # AD005 permanece no componente de governança.
        em_elaboracao = owner_em_elaboracao(tabela, owners_configurados)
        caminho = f"{tabela.get('codigo')}.PK"
        if pk.get('quantidade_referencias') == 0:
            registrar('AD020', caminho, 'atributos', 'ERRO',
                      'PK declarada sem atributos vinculados.', tabela,
                      em_elaboracao, pk.get('object_id'))
        if pk.get('codigo') or pk.get('nome') or pk.get('constraint_pk'):
            nomes(pk, caminho, 'pk', tabela, em_elaboracao)
        if pk.get('situacao') != 'identificada' or not pk.get('atributos'):
            continue
        colunas = [unico(tabela['atributos'], 'codigo', c) for c in pk['atributos']]
        tipos = [normalizar(c.get('tipo')) if c else '' for c in colunas]
        if all(t in ('timestamp', 'timestamptz') for t in tipos):
            registrar('AD021', caminho, 'atributos', 'ERRO',
                      'PK composta exclusivamente por timestamp.', tabela,
                      em_elaboracao, pk.get('object_id'))
        elif not all(conhecido(t) for t in tipos):
            registrar('AD021', caminho, 'atributos', 'REQUER_ANALISE',
                      'Tipos da PK não puderam ser confirmados.', tabela,
                      em_elaboracao, pk.get('object_id'))

    for ref in catalogo.get('relacionamentos', []):
        caminho = f"{ref.get('tabela_filha') or '?'}.{ref.get('codigo') or ref.get('id_objeto') or 'FK'}"
        pai = localizar(tabelas, ref, 'id_tabela_pai', 'tabela_pai')
        filha = localizar(tabelas, ref, 'id_tabela_filha', 'tabela_filha')
        pai_em_elaboracao = owner_em_elaboracao(pai, owners_configurados)
        filha_em_elaboracao = owner_em_elaboracao(filha, owners_configurados)
        em_elaboracao = pai_em_elaboracao or filha_em_elaboracao
        contexto = (
            pai if pai_em_elaboracao
            else filha if filha_em_elaboracao
            else filha or pai or {}
        )
        nomes(ref, caminho, 'fk', contexto, em_elaboracao)
        if not pai or not filha or not ref.get('atributos'):
            registrar('AD006', caminho, 'atributos', 'REQUER_ANALISE',
                      'Tabelas ou junções da referência não resolvidas.',
                      contexto, em_elaboracao, ref.get('object_id'))
            continue
        for join in ref['atributos']:
            cp = localizar(pai['atributos'], join, 'id_atributo_pai', 'atributo_pai')
            cf = localizar(filha['atributos'], join, 'id_atributo_filha', 'atributo_filha')
            tp = normalizar(cp.get('tipo')) if cp else ''
            tf = normalizar(cf.get('tipo')) if cf else ''
            par = f"{join.get('atributo_pai')} -> {join.get('atributo_filha')}"
            if not conhecido(tp) or not conhecido(tf):
                registrar('AD006', caminho, 'tipo', 'REQUER_ANALISE',
                          f'{par}: tipos não confirmados.', contexto,
                          em_elaboracao, ref.get('object_id'))
            elif tp != tf:
                tipos_inteiros = {'int2', 'int4', 'int8'}
                if (
                    tp.rstrip('[]') in tipos_inteiros
                    and tf.rstrip('[]') in tipos_inteiros
                ):
                    mensagem = (
                        f'{par}: divergência de capacidade inteira; '
                        f'pai {tp}, filha {tf}.'
                    )
                else:
                    mensagem = (
                        f'{par}: incompatibilidade de família de tipos; '
                        f'pai {tp}, filha {tf}.'
                    )
                registrar('AD006', caminho, 'tipo', 'ERRO',
                          mensagem, contexto, em_elaboracao, ref.get('object_id'))
    return resultados
