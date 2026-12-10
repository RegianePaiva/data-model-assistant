"""Executa a validação de governança do catálogo do PowerDesigner."""
from pathlib import Path
import json
from componentes.governanca import validar_governanca

BASE_DIR = Path(__file__).resolve().parent


def carregar_json(caminho):
    with caminho.open(encoding="utf-8-sig") as arquivo:
        return json.load(arquivo)


def main():
    try:
        atual = carregar_json(BASE_DIR / "modelos" / "catalogo.json")
        base = carregar_json(BASE_DIR / "modelos" / "catalogo_base.json")
        padroes = carregar_json(BASE_DIR / "padroes.json")
        relatorio = validar_governanca(atual, base, padroes)
    except (OSError, ValueError, KeyError, TypeError) as erro:
        print(f"PDM003: Não foi possível validar o modelo: {erro}")
        return 2

    print("\n--- Validação de governança do PDM ---")
    for item in relatorio["resultados"]:
        print(f"[{item['situacao']}] {item['regra']} | {item['objeto']}")
        print(f"  {item['mensagem']}")

    novos = sum(item["situacao"] == "NAO_CONFORME" for item in relatorio["resultados"])
    legados = sum(item["situacao"] == "LEGADO" for item in relatorio["resultados"])
    print(f"\nObjetos analisados: {relatorio['objetos_analisados']}")
    print(f"Objetos novos: {relatorio['objetos_novos']}")
    print(f"Inconformidades novas: {novos}")
    print(f"Ocorrências legadas: {legados}")
    return 1 if novos else 0


if __name__ == "__main__":
    raise SystemExit(main())
