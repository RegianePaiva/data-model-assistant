"""Executa governança e comparação somente de metadados do PDM com PostgreSQL."""
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from componentes.comparador import comparar_catalogos, gerar_relatorio_comparacao
from componentes.escopo import carregar_owners_local
from componentes.governanca import validar_governanca
from componentes.glossario import carregar_glossario
from componentes.relatorio_excel import exportar_comparacao
from interpretadores import powerdesigner, postgresql


BASE_DIR = Path(__file__).resolve().parent


def carregar_json(caminho: Path) -> dict[str, Any]:
    with caminho.open(encoding="utf-8-sig") as arquivo:
        dados = json.load(arquivo)
    if not isinstance(dados, dict):
        raise ValueError(f"O arquivo precisa conter um objeto JSON: {caminho}")
    return dados


def caminho_baseline(pdm: Path, configurado: Path | None = None) -> Path:
    if configurado is not None:
        return configurado
    return BASE_DIR / "modelos" / "baselines" / f"{pdm.stem}.json"


def executar(argumentos: argparse.Namespace) -> tuple[dict[str, Any], Path, Path]:
    caminho_pdm = argumentos.pdm.resolve()
    catalogo_modelo = powerdesigner.ler_modelo(caminho_pdm)

    caminho_base = caminho_baseline(caminho_pdm, argumentos.baseline)
    baseline = carregar_json(caminho_base) if caminho_base.is_file() else None

    padroes = carregar_json(BASE_DIR / "padroes.json")
    caminho_prefixos = BASE_DIR / "config_local" / "prefixos.json"
    prefixos = carregar_json(caminho_prefixos) if caminho_prefixos.is_file() else {}
    caminho_glossario = BASE_DIR / "config_local" / "glossario.json"
    glossario = (
        carregar_glossario(caminho_glossario)
        if caminho_glossario.is_file()
        else None
    )
    owners_em_elaboracao = carregar_owners_local(
        BASE_DIR / "config_local" / "modelos.json"
    )
    governanca = validar_governanca(
        catalogo_modelo,
        baseline,
        padroes,
        prefixos,
        glossario,
        owners_em_elaboracao,
    )
    if glossario is None:
        governanca["avisos"].append(
            "Glossário não encontrado; análise semântica e sugestões de Code desativadas."
        )

    catalogo_banco = postgresql.extrair_catalogo(
        host=argumentos.host,
        porta=argumentos.porta,
        banco=argumentos.banco,
        usuario=argumentos.usuario,
        executavel=argumentos.psql,
    )
    destino_catalogo = postgresql.salvar_catalogo(
        catalogo_banco,
        argumentos.catalogo_banco,
    )

    comparacao = comparar_catalogos(
        catalogo_modelo,
        catalogo_banco,
        owners_em_elaboracao=owners_em_elaboracao,
    )
    relatorio = gerar_relatorio_comparacao(
        catalogo_modelo,
        catalogo_banco,
        comparacao,
        governanca,
        baseline,
    )
    if catalogo_modelo.get("problemas_leitura"):
        relatorio["problemas_leitura"] = catalogo_modelo["problemas_leitura"]

    destino_relatorio = exportar_comparacao(relatorio, argumentos.relatorios)
    relatorio["destino_catalogo_banco"] = str(destino_catalogo)
    relatorio["destino_relatorio"] = str(destino_relatorio)
    return relatorio, destino_catalogo, destino_relatorio


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdm",
        type=Path,
        default=powerdesigner.PDM_PADRAO,
        help="Arquivo PDM a validar (padrão: Oferta V6 em elaboração).",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Baseline aprovada independente; se ausente, usa a baseline por modelo.",
    )
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--porta", type=int, default=5432)
    parser.add_argument("--banco", default="postgres")
    parser.add_argument("--usuario", default="assistente_ad")
    parser.add_argument("--psql", type=Path)
    parser.add_argument(
        "--catalogo-banco",
        type=Path,
        default=BASE_DIR / "modelos" / "catalogo_banco.json",
    )
    parser.add_argument(
        "--relatorios",
        type=Path,
        default=BASE_DIR / "relatorios",
    )
    argumentos = parser.parse_args()

    try:
        relatorio, caminho_catalogo, caminho_excel = executar(argumentos)
    except (
        OSError,
        UnicodeError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
        ET.ParseError,
    ) as erro:
        print(f"COMPARACAO001: Não foi possível concluir o diagnóstico: {erro}")
        return 2

    comparacao = relatorio["comparacao"]
    baseline = relatorio["baseline"]
    governanca = relatorio["governanca"]
    print(f"Modelo: {relatorio['arquivo_modelo']}")
    print(f"Banco: {relatorio['banco']} (PostgreSQL {relatorio['versao_postgresql']})")
    print("Transação de extração: somente leitura")
    print(
        f"Tabelas/colunas/relacionamentos no PDM: "
        f"{relatorio['tabelas_modelo']}/"
        f"{relatorio['colunas_modelo']}/"
        f"{relatorio['relacionamentos_modelo']}"
    )
    print("Schemas comparados: " + ", ".join(comparacao["schemas_comparados"]))
    print(
        f"Divergências: {len(comparacao['divergencias'])}; "
        f"avisos: {len(comparacao['avisos'])}; "
        f"governança: {len(governanca.get('resultados', []))}"
    )
    if not relatorio["baseline_disponivel"]:
        print("Baseline: ausente; nenhuma baseline foi criada ou alterada.")
    else:
        print(
            "Baseline por ObjectID — "
            f"novos: {len(baseline['novos'])}, "
            f"alterados: {len(baseline['alterados'])}, "
            f"removidos: {len(baseline['removidos'])}"
        )
    for problema in relatorio.get("problemas_leitura", []):
        print(
            f"{problema['codigo']}: {problema['quantidade']} caractere(s) XML "
            "inválido(s) removido(s) somente em memória."
        )
    print(f"Catálogo PostgreSQL: {caminho_catalogo}")
    print(f"Relatório Excel: {caminho_excel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
