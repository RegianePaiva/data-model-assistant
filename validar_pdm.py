"""Executa a validação de governança do catálogo do PowerDesigner."""
from pathlib import Path
import json
from componentes.governanca import validar_governanca
from componentes.escopo import carregar_owners_local
from componentes.glossario import carregar_glossario
from componentes.relatorio_excel import exportar_excel

BASE_DIR = Path(__file__).resolve().parent


def carregar_json(caminho):
    with caminho.open(encoding='utf-8-sig') as arquivo:
        return json.load(arquivo)


def main():
    try:
        atual = carregar_json(BASE_DIR / 'modelos' / 'catalogo.json')
        caminho_base = BASE_DIR / 'modelos' / 'catalogo_base.json'
        base = carregar_json(caminho_base) if caminho_base.exists() else None
        padroes = carregar_json(BASE_DIR / 'padroes.json')
        caminho_prefixos = BASE_DIR / 'config_local' / 'prefixos.json'
        prefixos = carregar_json(caminho_prefixos) if caminho_prefixos.exists() else {}
        caminho_glossario = BASE_DIR / 'config_local' / 'glossario.json'
        glossario = carregar_glossario(caminho_glossario) if caminho_glossario.exists() else None
        owners_em_elaboracao = carregar_owners_local(
            BASE_DIR / 'config_local' / 'modelos.json'
        )
        relatorio = validar_governanca(
            atual, base, padroes, prefixos, glossario, owners_em_elaboracao
        )
        if glossario is None:
            relatorio['avisos'].append('Glossário não encontrado: comparação semântica e sugestões de Code desativadas.')
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
        print(f'PDM003: Não foi possível validar o modelo: {erro}')
        return 2

    print('\n--- Validação de governança do PDM ---')
    for aviso in relatorio['avisos']:
        print(f'ATENÇÃO: {aviso}')
    for item in relatorio['resultados']:
        escopo = 'EM ELABORAÇÃO' if item.get('em_elaboracao') else 'CONSOLIDADA'
        print(f"[{item['gravidade']}] {escopo} | {item['regra']} | {item['objeto']} | {item['origem']}")
        print(f"  Propriedade(s): {item['propriedade']}")
        print(f"  {item['mensagem']}")
        if item.get('sugestoes'):
            print('  Alternativas de Code (revisar antes de aplicar):')
            for i, sugestao in enumerate(item['sugestoes'], 1):
                print(f"    {i}. {sugestao['codigo']} ({sugestao['tamanho']} caracteres)")
                if sugestao['substituicoes']:
                    print('       ' + ', '.join(f"{t['termo']} -> {t['abreviatura']}" for t in sugestao['substituicoes']))
        elif item.get('observacao_sugestao'):
            print(f"  {item['observacao_sugestao']}")
    print(f"\nObjetos analisados: {relatorio['objetos_analisados']}")
    print(
        "Objetos em elaboração analisados separadamente: "
        f"{relatorio['objetos_em_elaboracao_analisados']}"
    )
    novos = relatorio['objetos_novos']
    print(f"Objetos novos: {novos if novos is not None else 'não comparado'}")
    consolidados = [
        item for item in relatorio['resultados']
        if not item.get('em_elaboracao')
    ]
    for gravidade, rotulo in [('ERRO', 'Erros'), ('NOTIFICACAO', 'Notificações'), ('REQUER_ANALISE', 'Requer análise')]:
        total = sum(item['gravidade'] == gravidade for item in consolidados)
        print(f'{rotulo}: {total}')
    print(
        "Ocorrências em elaboração: "
        f"{len(relatorio['resultados_em_elaboracao'])}"
    )
    cobertura = relatorio['cobertura_datatype']
    print(f"AD019 - Tipos avaliados: {cobertura['avaliadas']}")
    print(f"AD019 - Colunas sem regra: {cobertura['sem_regra']}")
    print(f"AD019 - Tipos que requerem análise: {cobertura['requer_analise']}")
    cobertura_em_elaboracao = relatorio['cobertura_datatype_em_elaboracao']
    print(
        "AD019 em elaboração - Tipos avaliados: "
        f"{cobertura_em_elaboracao['avaliadas']}"
    )
    auditoria = relatorio['cobertura_auditoria']
    if auditoria['habilitada']:
        print(
            "Cobertura de auditoria consolidada: "
            f"{auditoria['conformes']}/{auditoria['tabelas_consolidadas']} conformes; "
            f"{auditoria['pendentes']} pendentes; "
            f"{auditoria['tabelas_em_elaboracao_excluidas']} em elaboração excluídas."
        )
    if relatorio['prefixos_sem_regra']:
        print('Prefixos sem regra: ' + ', '.join(f'{p}: {n}' for p, n in sorted(relatorio['prefixos_sem_regra'].items())))
    try:
        destino = exportar_excel(relatorio, atual, BASE_DIR / 'relatorios')
        print(f'Relatório Excel: {destino}')
    except ImportError:
        print('Excel não gerado: instale openpyxl com python -m pip install openpyxl.')
        return 2
    except (OSError, ValueError) as erro:
        print(f'Excel não gerado: {erro}')
        return 2
    return 1 if any(item['gravidade'] == 'ERRO' for item in consolidados) else 0


if __name__ == '__main__':
    raise SystemExit(main())
