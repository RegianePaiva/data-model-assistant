"""Consulta local e diagnóstico do glossário de nomenclatura."""
from pathlib import Path
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict

BASE_DIR = Path(__file__).resolve().parent.parent
ARQUIVO = BASE_DIR / 'config_local' / 'glossario.json'


def normalizar_termo(texto):
    """Padroniza acentos, espaços, hífens e caixa para consulta exata."""
    texto = ''.join(c for c in unicodedata.normalize('NFKD', texto)
                    if not unicodedata.combining(c))
    return re.sub(r'[^A-Z0-9]+', '_', texto.upper()).strip('_')


def carregar_glossario(arquivo=ARQUIVO):
    with Path(arquivo).open(encoding='utf-8-sig') as f:
        dados = json.load(f)
    if not isinstance(dados.get('termos'), dict):
        raise ValueError('O glossário deve conter um objeto termos.')
    return dados


def consultar_termo(glossario, termo):
    """Recupera o conceito; não inventa abreviações nem decide pendências."""
    return glossario['termos'].get(normalizar_termo(termo))


def diagnosticar(glossario):
    """Resume a base e sinaliza ambiguidades para revisão humana."""
    termos = glossario['termos']
    contagem = Counter(t['situacao'] for t in termos.values())
    por_abreviatura = defaultdict(list)
    for termo, dados in termos.items():
        abreviatura = dados.get('abreviatura')
        if abreviatura and abreviatura != termo:
            por_abreviatura[abreviatura].append(termo)
    compartilhadas = {a: ts for a, ts in por_abreviatura.items() if len(ts) > 1}
    pendencias = [t for t, d in termos.items() if d['situacao'] == 'revisar']
    return contagem, compartilhadas, pendencias


def main():
    try:
        glossario = carregar_glossario()
    except (OSError, ValueError) as erro:
        print(f'GLO001: Não foi possível carregar o glossário: {erro}')
        return 1
    if len(sys.argv) > 1:
        termo = ' '.join(sys.argv[1:])
        dados = consultar_termo(glossario, termo)
        if dados is None:
            print('Termo não cadastrado. Requer análise.')
        else:
            print(f'Termo: {normalizar_termo(termo)}')
            print(f'Situação: {dados["situacao"]}')
            print(f'Abreviatura: {dados.get("abreviatura") or "Não definida para uso automático"}')
            if dados.get('motivo_revisao'):
                print(dados['motivo_revisao'])
        return 0
    contagem, compartilhadas, pendencias = diagnosticar(glossario)
    print('--- Diagnóstico do glossário ---')
    print(f'Total de termos: {len(glossario["termos"])}')
    for situacao, total in sorted(contagem.items()):
        print(f'{situacao}: {total}')
    print('\nAbreviaturas compartilhadas (revisão contextual):')
    for abreviatura, termos in sorted(compartilhadas.items()):
        print(f'{abreviatura}: {", ".join(termos)}')
    print('\nTermos a revisar:')
    for termo in pendencias:
        print(f'- {termo}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
