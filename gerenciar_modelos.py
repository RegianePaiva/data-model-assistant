"""Descobre, inventaria e valida modelos PowerDesigner locais/OneDrive."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from componentes.comparador import (
    comparar_baseline,
    comparar_catalogos,
    gerar_relatorio_comparacao,
)
from componentes.comparacao_estrutural import (
    carregar_classificacoes_schemas,
    comparar_catalogos_detalhados,
    exportar_comparacao_estrutural,
)
from componentes.escopo import owners_em_elaboracao_configurados
from componentes.governanca import (
    validar_consistencia_prefixos,
    validar_governanca,
)
from componentes.glossario import carregar_glossario
from componentes.painel_oferta import gerar_painel, usa_painel
from componentes.publicacao import abrir_painel, publicar_painel
from componentes.piloto import consolidar, previa_retencao
from componentes.relatorio_excel import exportar_comparacao, exportar_excel
from interpretadores import powerdesigner, postgresql


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PADRAO = BASE_DIR / "config_local" / "modelos.json"
PADRAO_ESTADO = "config_local/modelos_estado.json"
PADRAO_INVENTARIO = "relatorios/inventario_modelos.json"
PADRAO_CATALOGO_BANCO = "config_local/catalogo_banco.json"
PADRAO_CLASSIFICACAO_SCHEMAS = "config_local/classificacao_schemas.json"
PADROES_TEMPORARIOS = re.compile(
    r"(?:^|[._-])(?:tmp|temp|temporary|partial|download)(?:[._-]|$)",
    re.IGNORECASE,
)
VERSAO_EXPLICITA = re.compile(
    r"(?<![A-Za-z0-9])v(\d+(?:\.\d+)*)(?!\d)",
    re.IGNORECASE,
)
VERSAO_NUMERICA = re.compile(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)*)(?!\d)")


def carregar_json(caminho: Path) -> dict[str, Any]:
    with caminho.open(encoding="utf-8-sig") as arquivo:
        dados = json.load(arquivo)
    if not isinstance(dados, dict):
        raise ValueError(f"O arquivo precisa conter um objeto JSON: {caminho}")
    return dados


def salvar_json_atomico(dados: dict[str, Any], caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=caminho.parent,
            prefix=f".{caminho.name}.",
            suffix=".tmp",
            delete=False,
        ) as arquivo:
            temporario = Path(arquivo.name)
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            arquivo.write("\n")
        temporario.replace(caminho)
    finally:
        if temporario is not None and temporario.exists():
            temporario.unlink()


def caminho_local(valor: str) -> Path:
    caminho = Path(valor)
    return caminho if caminho.is_absolute() else BASE_DIR / caminho


def carregar_configuracao(caminho: Path) -> dict[str, Any]:
    configuracao = carregar_json(caminho)
    raiz = configuracao.get("raiz")
    pastas = configuracao.get("pastas")
    postgres_config = configuracao.get("postgres")
    if not isinstance(raiz, str) or not raiz:
        raise ValueError("A configuração precisa informar 'raiz'.")
    if not isinstance(pastas, list) or not pastas:
        raise ValueError("A configuração precisa informar a lista 'pastas'.")
    if not isinstance(postgres_config, dict):
        raise ValueError("A configuração precisa informar 'postgres'.")
    owners_em_elaboracao_configurados(
        configuracao.get("owners_em_elaboracao")
    )
    for pasta in pastas:
        if not isinstance(pasta, dict) or not all(
            isinstance(pasta.get(chave), str) and pasta[chave]
            for chave in ("nome", "categoria", "finalidade")
        ):
            raise ValueError("Cada pasta precisa de nome, categoria e finalidade.")
    return configuracao


def _versao_do_nome(nome: str) -> tuple[int, ...] | None:
    stem = Path(nome).stem
    ocorrencias = VERSAO_EXPLICITA.findall(stem) or VERSAO_NUMERICA.findall(stem)
    if not ocorrencias:
        return None
    partes = [int(parte) for parte in ocorrencias[-1].split(".")]
    while len(partes) > 1 and partes[-1] == 0:
        partes.pop()
    return tuple(partes)


def _formatar_versao(versao: tuple[int, ...] | None) -> str:
    return "sem versão" if versao is None else "v" + ".".join(map(str, versao))


def classificar_modelo(nome: str) -> dict[str, Any]:
    stem = Path(nome).stem
    normalizado = unicodedata.normalize("NFKD", stem.casefold())
    normalizado = "".join(
        caractere for caractere in normalizado
        if not unicodedata.combining(caractere)
    )
    tokens = re.sub(r"[^a-z0-9]+", "_", normalizado).strip("_")
    baseline = bool(re.search(r"(?:^|_)baseline(?:_|$)", tokens))
    elaboracao = bool(re.search(r"(?:^|_)em_elaboracao(?:_|$)", tokens))
    classificacao = (
        "conflito"
        if baseline and elaboracao
        else "baseline"
        if baseline
        else "em_elaboracao"
        if elaboracao
        else "nao_classificado"
    )
    versao = _versao_do_nome(nome)
    return {
        "classificacao": classificacao,
        "versao": list(versao) if versao is not None else None,
        "versao_texto": _formatar_versao(versao),
    }


def selecionar_modelos(modelos: list[dict[str, Any]]) -> dict[str, Any]:
    conflitos = []
    classificados = [
        modelo for modelo in modelos
        if modelo["classificacao"] in ("baseline", "em_elaboracao")
    ]
    for classificacao in ("baseline", "em_elaboracao"):
        por_versao: dict[tuple[int, ...] | None, list[dict[str, Any]]] = {}
        for modelo in classificados:
            if modelo["classificacao"] != classificacao:
                continue
            versao = tuple(modelo["versao"]) if modelo["versao"] is not None else None
            por_versao.setdefault(versao, []).append(modelo)
        for versao, itens in por_versao.items():
            if len(itens) > 1:
                conflitos.append(
                    f"{classificacao}: {len(itens)} arquivos na versão "
                    f"{_formatar_versao(versao)}."
                )
        if None in por_versao:
            conflitos.append(f"{classificacao}: arquivo(s) sem versão numérica.")

    def mais_recente(
        classificacao: str,
        exigir_versao_numerica: bool = False,
    ) -> dict[str, Any] | None:
        candidatos = [
            modelo for modelo in classificados
            if modelo["classificacao"] == classificacao
            and (
                not exigir_versao_numerica
                or modelo["versao"] is not None
            )
        ]
        if not candidatos:
            return None
        ranking = lambda item: (
            tuple(item["versao"]) if item["versao"] is not None else (-1,)
        )
        maior = max(ranking(item) for item in candidatos)
        topo = [item for item in candidatos if ranking(item) == maior]
        return topo[0] if len(topo) == 1 else None

    baseline = mais_recente("baseline", exigir_versao_numerica=True)
    elaboracao = mais_recente("em_elaboracao")
    selecionado = elaboracao if elaboracao is not None else (
        baseline if not any(
            modelo["classificacao"] == "em_elaboracao"
            for modelo in classificados
        ) else None
    )
    if elaboracao is None and any(
        modelo["classificacao"] == "em_elaboracao"
        for modelo in classificados
    ):
        conflitos.append("Em elaboração: empate na versão mais alta; seleção suspensa.")
    baselines = [
        modelo for modelo in classificados
        if modelo["classificacao"] == "baseline"
    ]
    if baseline is None and baselines:
        if any(modelo["versao"] is not None for modelo in baselines):
            conflitos.append("Baseline: empate na versão mais alta; baseline histórica ambígua.")
        else:
            conflitos.append("Baseline sem versão numérica; seleção suspensa.")
    if any(modelo["classificacao"] == "conflito" for modelo in modelos):
        conflitos.append("Há arquivo classificado simultaneamente como baseline e elaboração.")
    return {
        "baseline": baseline,
        "elaboracao": elaboracao,
        "selecionado": selecionado,
        "conflitos": conflitos,
    }


def _temporario(nome: str) -> bool:
    nome_casefold = nome.casefold()
    stem = Path(nome).stem
    return (
        nome_casefold.startswith("~$")
        or bool(PADROES_TEMPORARIOS.search(stem))
    )


def _listar_pdm(raiz: Path) -> list[Path]:
    if not raiz.is_dir():
        raise OSError(f"Pasta indisponível: {raiz}")
    arquivos: list[Path] = []
    erros: list[str] = []

    def registrar_erro(erro: OSError) -> None:
        erros.append(str(erro))

    for diretorio, _, nomes in os.walk(raiz, onerror=registrar_erro):
        for nome in nomes:
            caminho = Path(diretorio) / nome
            if caminho.suffix.casefold() == ".pdm" and not _temporario(nome):
                arquivos.append(caminho)
    if erros:
        raise OSError("; ".join(erros))
    return sorted(arquivos, key=lambda item: str(item).casefold())


def _hash_arquivo(caminho: Path) -> str:
    digest = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def _ler_modelo(caminho: Path) -> tuple[dict[str, Any], str]:
    hash_antes = _hash_arquivo(caminho)
    catalogo = powerdesigner.ler_modelo(caminho)
    hash_depois = _hash_arquivo(caminho)
    if hash_antes != hash_depois:
        raise OSError(f"O arquivo mudou durante a leitura: {caminho}")
    return catalogo, hash_depois


def _carregar_estado(caminho: Path) -> dict[str, Any]:
    if not caminho.exists():
        return {"pastas": {}, "historico_baselines": {}}
    estado = carregar_json(caminho)
    estado.setdefault("pastas", {})
    estado.setdefault("historico_baselines", {})
    if not isinstance(estado["pastas"], dict) or not isinstance(
        estado["historico_baselines"], dict
    ):
        raise ValueError(f"Estado local inválido: {caminho}")
    return estado


def _ler_pasta(
    pasta_config: dict[str, str],
    raiz_compartilhada: Path,
    pasta_anterior: dict[str, Any] | None,
    historico_baselines: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    nome_pasta = pasta_config["nome"]
    raiz_pasta = raiz_compartilhada / nome_pasta
    try:
        caminhos = _listar_pdm(raiz_pasta)
        modelos = []
        for caminho in caminhos:
            catalogo, hash_atual = _ler_modelo(caminho)
            relativo = caminho.relative_to(raiz_compartilhada).as_posix()
            classificacao = classificar_modelo(caminho.name)
            anterior = next(
                (
                    modelo for modelo in (pasta_anterior or {}).get("modelos", [])
                    if modelo.get("caminho") == relativo
                ),
                None,
            )
            status_hash = (
                "INICIAL"
                if pasta_anterior is None
                else "NOVO"
                if anterior is None
                else "INALTERADO"
                if anterior.get("sha256") == hash_atual
                else "ALTERADO"
            )
            modelo = {
                "caminho": relativo,
                "nome": caminho.name,
                "sha256": hash_atual,
                "status_hash": status_hash,
                **classificacao,
                "catalogo": catalogo,
            }
            if classificacao["classificacao"] == "baseline":
                hash_registrado = historico_baselines.get(relativo, {}).get(
                    "sha256_registrado"
                )
                modelo["baseline_alterada"] = (
                    hash_registrado is not None and hash_registrado != hash_atual
                )
            else:
                modelo["baseline_alterada"] = False
            modelos.append(modelo)
        selecao = selecionar_modelos(modelos)
        catalogos_necessarios = {
            modelo["caminho"]
            for modelo in (
                selecao["baseline"],
                selecao["elaboracao"],
                selecao["selecionado"],
            )
            if modelo is not None
        }
        for modelo in modelos:
            modelo["problemas_leitura"] = modelo["catalogo"].get(
                "problemas_leitura", []
            )
            if modelo["caminho"] not in catalogos_necessarios:
                del modelo["catalogo"]
        modelos_anteriores = {
            modelo.get("caminho") for modelo in (pasta_anterior or {}).get("modelos", [])
        }
        caminhos_atuais = {modelo["caminho"] for modelo in modelos}
        removidos = sorted(modelos_anteriores - caminhos_atuais)
        snapshot = {
            "modelos": modelos,
            **selecao,
            "status_leitura": "OK",
            "erro_leitura": "",
            "removidos": removidos,
        }
        return snapshot, True
    except (OSError, UnicodeError, ValueError, ET.ParseError, RuntimeError) as erro:
        snapshot_anterior = pasta_anterior or {
            "modelos": [],
            "baseline": None,
            "elaboracao": None,
            "selecionado": None,
            "conflitos": [],
            "removidos": [],
        }
        snapshot = {
            **snapshot_anterior,
            "status_leitura": "FALHA",
            "erro_leitura": str(erro),
            "catalogo_preservado": pasta_anterior is not None,
        }
        return snapshot, False


def _resumo_modelo(modelo: dict[str, Any] | None) -> str:
    if modelo is None:
        return "—"
    return f"{modelo['nome']} ({modelo['versao_texto']})"


def _pendencias(snapshot: dict[str, Any]) -> list[str]:
    pendencias = list(snapshot.get("conflitos", []))
    if snapshot.get("status_leitura") == "FALHA":
        pendencias.append(f"Falha de leitura/sincronização: {snapshot['erro_leitura']}")
        if snapshot.get("catalogo_preservado"):
            pendencias.append("Mantido o último catálogo válido.")
    if snapshot.get("status_leitura") == "OK" and snapshot.get("baseline") is None:
        pendencias.append("Nenhuma baseline identificada.")
    if snapshot.get("status_leitura") == "OK" and snapshot.get("elaboracao") is None:
        pendencias.append("Sem modelo em elaboração; seleção usa a baseline mais alta.")
    modelos_com_problemas = [
        modelo for modelo in snapshot.get("modelos", [])
        if modelo.get("problemas_leitura")
    ]
    if modelos_com_problemas:
        pendencias.append(
            f"{len(modelos_com_problemas)} arquivo(s) PDM com caracteres XML inválidos; "
            "tratados somente em memória."
        )
    for modelo in snapshot.get("modelos", []):
        if modelo.get("baseline_alterada"):
            pendencias.append(f"Baseline alterada após registro: {modelo['nome']}.")
        if modelo.get("status_hash") == "NOVO":
            pendencias.append(f"Novo arquivo detectado por hash: {modelo['nome']}.")
        if modelo.get("status_hash") == "ALTERADO":
            pendencias.append(f"Conteúdo alterado por hash: {modelo['nome']}.")
    return list(dict.fromkeys(pendencias))


def _gerar_inventario(config: dict[str, Any], estado: dict[str, Any]) -> dict[str, Any]:
    raiz = Path(config["raiz"])
    pastas_estado: dict[str, Any] = estado["pastas"]
    historico_baselines: dict[str, Any] = estado["historico_baselines"]
    linhas = []
    relatorios_pastas = {}

    for item in config["pastas"]:
        anterior = pastas_estado.get(item["nome"])
        snapshot, sucesso = _ler_pasta(
            item,
            raiz,
            anterior,
            historico_baselines,
        )
        if sucesso:
            pastas_estado[item["nome"]] = snapshot
            for modelo in snapshot["modelos"]:
                if modelo["classificacao"] == "baseline":
                    historico = historico_baselines.get(modelo["caminho"], {})
                    hash_registrado = historico.get(
                        "sha256_registrado",
                        modelo["sha256"],
                    )
                    historico_baselines[modelo["caminho"]] = {
                        "sha256_registrado": hash_registrado,
                        "sha256_atual": modelo["sha256"],
                        "ultima_verificacao": datetime.now().astimezone().isoformat(),
                    }

        baseline = snapshot.get("baseline")
        elaboracao = snapshot.get("elaboracao")
        selecionado = snapshot.get("selecionado")
        catalogo_selecionado = selecionado.get("catalogo", {}) if selecionado else {}
        numero_tabelas = len(catalogo_selecionado.get("tabelas", []))
        numero_colunas = sum(
            len(tabela.get("atributos", []))
            for tabela in catalogo_selecionado.get("tabelas", [])
        )
        pendencias = _pendencias(snapshot)
        linha = {
            "microsservico": item["nome"],
            "categoria": item["categoria"],
            "finalidade": item["finalidade"],
            "baseline": _resumo_modelo(baseline),
            "baseline_arquivo": baseline.get("caminho") if baseline else None,
            "modelo_em_elaboracao": _resumo_modelo(elaboracao),
            "elaboracao_arquivo": elaboracao.get("caminho") if elaboracao else None,
            "versao_selecionada": (
                f"{selecionado['versao_texto']} "
                f"({'em elaboração' if selecionado['classificacao'] == 'em_elaboracao' else 'baseline'})"
                if selecionado else "AMBÍGUA / NÃO SELECIONADA"
            ),
            "modelo_selecionado": selecionado.get("caminho") if selecionado else None,
            "tabelas": numero_tabelas,
            "colunas": numero_colunas,
            "situacao_leitura": snapshot.get("status_leitura", "INDEFINIDA"),
            "pendencias": pendencias,
            "conflitos": snapshot.get("conflitos", []),
            "removidos": snapshot.get("removidos", []),
        }
        linhas.append(linha)
        relatorios_pastas[item["nome"]] = {
            "categoria": item["categoria"],
            "finalidade": item["finalidade"],
            "inventario": linha,
            "modelos": snapshot.get("modelos", []),
        }

    return {
        "gerado_em": datetime.now().astimezone().isoformat(),
        "raiz": str(raiz),
        "pastas": linhas,
        "detalhes": relatorios_pastas,
    }


def executar_inventario(configuracao: Path) -> tuple[dict[str, Any], Path]:
    config = carregar_configuracao(configuracao)
    caminho_estado = caminho_local(config.get("estado", PADRAO_ESTADO))
    caminho_inventario = caminho_local(config.get("inventario", PADRAO_INVENTARIO))
    estado = _carregar_estado(caminho_estado)
    inventario = _gerar_inventario(config, estado)
    salvar_json_atomico(estado, caminho_estado)
    inventario_publico = {
        **inventario,
        "detalhes": {
            nome: {
                **detalhe,
                "modelos": [
                    {
                        chave: valor
                        for chave, valor in modelo.items()
                        if chave != "catalogo"
                    }
                    for modelo in detalhe["modelos"]
                ],
            }
            for nome, detalhe in inventario["detalhes"].items()
        },
    }
    salvar_json_atomico(inventario_publico, caminho_inventario)
    return inventario, caminho_inventario


def obter_catalogo_selecionado(
    microsservico: str,
    configuracao: Path = CONFIG_PADRAO,
) -> tuple[dict[str, Any], dict[str, Any]]:
    inventario, _ = executar_inventario(configuracao)
    detalhe = inventario["detalhes"].get(microsservico)
    if detalhe is None:
        raise ValueError(f"Microsserviço não configurado: {microsservico}")

    estado = detalhe["inventario"]
    caminho_selecionado = estado.get("modelo_selecionado")
    if not caminho_selecionado:
        conflitos = "; ".join(estado.get("conflitos", []))
        detalhe_erro = conflitos or "Nenhum modelo foi selecionado."
        raise ValueError(
            f"Não há modelo selecionado para {microsservico}: {detalhe_erro}"
        )

    selecionado = next(
        (
            modelo for modelo in detalhe["modelos"]
            if modelo.get("caminho") == caminho_selecionado
        ),
        None,
    )
    if selecionado is None or not isinstance(selecionado.get("catalogo"), dict):
        raise ValueError(
            f"O catálogo selecionado de {microsservico} não está disponível."
        )
    return selecionado["catalogo"], estado


def imprimir_inventario(inventario: dict[str, Any]) -> None:
    cabecalhos = (
        "Microsserviço",
        "Finalidade",
        "Baseline identificada",
        "Modelo em elaboração",
        "Versão selecionada",
        "Tabelas",
        "Colunas",
        "Situação da leitura",
        "Pendências",
    )
    linhas = []
    for item in inventario["pastas"]:
        linhas.append((
            item["microsservico"],
            item["finalidade"],
            item["baseline"],
            item["modelo_em_elaboracao"],
            item["versao_selecionada"],
            str(item["tabelas"]),
            str(item["colunas"]),
            item["situacao_leitura"],
            "; ".join(item["pendencias"]) or "—",
        ))
    larguras = [
        max(len(cabecalhos[indice]), *(len(linha[indice]) for linha in linhas))
        for indice in range(len(cabecalhos))
    ]
    print(" | ".join(valor.ljust(larguras[indice]) for indice, valor in enumerate(cabecalhos)))
    print("-+-".join("-" * largura for largura in larguras))
    for linha in linhas:
        print(" | ".join(valor.ljust(larguras[indice]) for indice, valor in enumerate(linha)))


def _selecionadas_para_validacao(
    configuracao: dict[str, Any],
    inventario: dict[str, Any],
    pasta_alvo: str | None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    selecionadas = [
        (pasta_config, inventario["detalhes"].get(pasta_config["nome"], {}))
        for pasta_config in configuracao["pastas"]
        if pasta_alvo is None or pasta_config["nome"] == pasta_alvo
    ]
    if pasta_alvo and not any(item["nome"] == pasta_alvo for item, _ in selecionadas):
        raise ValueError(f"Pasta não configurada: {pasta_alvo}")
    return [
        (item, detalhe)
        for item, detalhe in selecionadas
        if detalhe.get("inventario", {}).get("modelo_selecionado")
    ]


def _carregar_regras_governanca() -> tuple[
    dict[str, Any], dict[str, Any], Any
]:
    padroes = carregar_json(BASE_DIR / "padroes.json")
    caminho_prefixos = BASE_DIR / "config_local" / "prefixos.json"
    prefixos = carregar_json(caminho_prefixos) if caminho_prefixos.is_file() else {}
    validar_consistencia_prefixos(padroes, prefixos)
    caminho_glossario = BASE_DIR / "config_local" / "glossario.json"
    glossario = (
        carregar_glossario(caminho_glossario)
        if caminho_glossario.is_file()
        else None
    )
    return padroes, prefixos, glossario


def _executar_governanca(
    configuracao: dict[str, Any],
    inventario: dict[str, Any],
    pasta_alvo: str | None,
    baseline_override: Path | None = None,
) -> list[dict[str, Any]]:
    utilizaveis = _selecionadas_para_validacao(
        configuracao,
        inventario,
        pasta_alvo,
    )
    if not utilizaveis:
        print("Nenhum modelo selecionado sem ambiguidade para validar.")
        return []

    padroes, prefixos, glossario = _carregar_regras_governanca()
    if baseline_override is not None and pasta_alvo is None:
        raise ValueError("--baseline exige selecionar uma única pasta com --pasta.")
    catalogo_baseline_override = (
        carregar_json(baseline_override) if baseline_override is not None else None
    )

    pasta_relatorios = caminho_local(configuracao.get("relatorios", "relatorios"))
    pasta_relatorios.mkdir(parents=True, exist_ok=True)
    resultados = []

    for pasta_config, detalhe in utilizaveis:
        inventario_pasta = detalhe["inventario"]
        modelos = {modelo["caminho"]: modelo for modelo in detalhe["modelos"]}
        selecionado = modelos[inventario_pasta["modelo_selecionado"]]
        baseline = modelos.get(inventario_pasta["baseline_arquivo"])
        catalogo_ativo = selecionado["catalogo"]
        catalogo_baseline = (
            catalogo_baseline_override
            if catalogo_baseline_override is not None
            else baseline["catalogo"] if baseline else None
        )
        governanca = validar_governanca(
            catalogo_ativo,
            catalogo_baseline,
            padroes,
            prefixos,
            glossario,
            configuracao.get("owners_em_elaboracao"),
        )
        if glossario is None:
            governanca["avisos"].append(
                "Glossário não encontrado; análise semântica desativada."
            )
        relatorio = {
            **governanca,
            "arquivo_modelo": selecionado["nome"],
            "identificacao": inventario_pasta,
        }
        destino_excel = exportar_excel(
            relatorio,
            catalogo_ativo,
            pasta_relatorios,
        )
        destino_json = pasta_relatorios / (
            f"validacao_governanca_{pasta_config['nome']}_"
            f"{datetime.now():%Y%m%d_%H%M%S_%f}.json"
        )
        salvar_json_atomico(relatorio, destino_json)
        resultados.append({
            "pasta": pasta_config["nome"],
            "modelo": selecionado["nome"],
            "governanca": len(governanca["resultados"]),
            "relatorio_excel": str(destino_excel),
            "relatorio_json": str(destino_json),
            "resultados": governanca["resultados"],
        })
    return resultados


def _executar_validacao(
    configuracao: dict[str, Any],
    inventario: dict[str, Any],
    pasta_alvo: str | None,
    baseline_override: Path | None = None,
) -> tuple[list[dict[str, Any]], Path | None]:
    utilizaveis = _selecionadas_para_validacao(
        configuracao,
        inventario,
        pasta_alvo,
    )
    if not utilizaveis:
        print("Nenhum modelo selecionado sem ambiguidade para validar.")
        return [], None

    padroes, prefixos, glossario = _carregar_regras_governanca()
    if baseline_override is not None and pasta_alvo is None:
        raise ValueError("--baseline exige selecionar uma única pasta com --pasta.")
    catalogo_baseline_override = (
        carregar_json(baseline_override) if baseline_override is not None else None
    )
    banco_config = configuracao["postgres"]
    catalogo_banco = postgresql.extrair_catalogo(
        host=banco_config.get("host", "localhost"),
        porta=banco_config.get("porta", 5432),
        banco=banco_config.get("banco", "postgres"),
        usuario=banco_config.get("usuario", "assistente_ad"),
        executavel=banco_config.get("psql"),
    )
    destino_banco = caminho_local(
        configuracao.get("catalogo_banco", PADRAO_CATALOGO_BANCO)
    )
    postgresql.salvar_catalogo(catalogo_banco, destino_banco)

    pasta_relatorios = caminho_local(configuracao.get("relatorios", "relatorios"))
    pasta_relatorios.mkdir(parents=True, exist_ok=True)
    resultados = []

    for pasta_config, detalhe in utilizaveis:
        inventario_pasta = detalhe["inventario"]
        modelos = {modelo["caminho"]: modelo for modelo in detalhe["modelos"]}
        selecionado = modelos[inventario_pasta["modelo_selecionado"]]
        baseline = modelos.get(inventario_pasta["baseline_arquivo"])
        elaboracao = modelos.get(inventario_pasta["elaboracao_arquivo"])
        catalogo_ativo = selecionado["catalogo"]
        catalogo_baseline = (
            catalogo_baseline_override
            if catalogo_baseline_override is not None
            else baseline["catalogo"] if baseline else None
        )
        catalogo_elaboracao = elaboracao["catalogo"] if elaboracao else None

        governanca = validar_governanca(
            catalogo_ativo,
            catalogo_baseline,
            padroes,
            prefixos,
            glossario,
            configuracao.get("owners_em_elaboracao"),
        )
        if glossario is None:
            governanca["avisos"].append(
                "Glossário não encontrado; análise semântica desativada."
            )
        owners_em_elaboracao = configuracao.get("owners_em_elaboracao")
        comparacao_ativo_banco = comparar_catalogos(
            catalogo_ativo,
            catalogo_banco,
            owners_em_elaboracao=owners_em_elaboracao,
        )
        relatorio = gerar_relatorio_comparacao(
            catalogo_ativo,
            catalogo_banco,
            comparacao_ativo_banco,
            governanca,
            catalogo_baseline,
        )
        comparacao_baseline_banco = (
            comparar_catalogos(
                catalogo_baseline,
                catalogo_banco,
                owners_em_elaboracao=owners_em_elaboracao,
            )
            if catalogo_baseline is not None
            else None
        )
        diff_baseline_elaboracao = (
            comparar_baseline(catalogo_elaboracao, catalogo_baseline)
            if catalogo_elaboracao is not None and catalogo_baseline is not None
            else None
        )
        relatorio["comparacao_baseline_postgresql"] = comparacao_baseline_banco
        relatorio["comparacao_baseline_elaboracao"] = diff_baseline_elaboracao
        relatorio["identificacao"] = {
            **inventario_pasta,
            **(
                {"baseline_arquivo": str(baseline_override)}
                if baseline_override is not None
                else {}
            ),
        }
        destino_excel = exportar_comparacao(relatorio, pasta_relatorios)
        destino_json = pasta_relatorios / (
            f"validacao_{pasta_config['nome']}_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
        )
        salvar_json_atomico(relatorio, destino_json)
        resultados.append({
            "pasta": pasta_config["nome"],
            "modelo": selecionado["nome"],
            "tabelas": relatorio["tabelas_modelo"],
            "colunas": relatorio["colunas_modelo"],
            "objetos_novos": len(relatorio["baseline"]["novos"]),
            "objetos_alterados": len(relatorio["baseline"]["alterados"]),
            "objetos_removidos": len(relatorio["baseline"]["removidos"]),
            "divergencias_postgresql": len(comparacao_ativo_banco["divergencias"]),
            "governanca": len([
                resultado for resultado in governanca["resultados"]
                if not resultado.get("em_elaboracao")
            ]),
            "governanca_em_elaboracao": len(
                governanca["resultados_em_elaboracao"]
            ),
            "comparacao_baseline_postgresql": (
                len(comparacao_baseline_banco["divergencias"])
                if comparacao_baseline_banco is not None else None
            ),
            "comparacao_baseline_elaboracao": (
                sum(len(diff_baseline_elaboracao[chave]) for chave in diff_baseline_elaboracao)
                if diff_baseline_elaboracao is not None else None
            ),
            "relatorio_excel": str(destino_excel),
            "relatorio_json": str(destino_json),
        })
    return resultados, destino_banco


def _executar_comparacao_estrutural(
    configuracao: dict[str, Any],
    inventario: dict[str, Any],
    pasta_alvo: str | None,
    caminho_classificacoes: Path,
) -> list[dict[str, Any]]:
    pastas = [
        item for item in configuracao["pastas"]
        if pasta_alvo is None or item["nome"] == pasta_alvo
    ]
    if pasta_alvo and not any(
        item["nome"] == pasta_alvo for item in configuracao["pastas"]
    ):
        raise ValueError(f"Pasta não configurada: {pasta_alvo}")

    classificacoes = carregar_classificacoes_schemas(caminho_classificacoes)
    banco_config = configuracao["postgres"]
    catalogo_banco = postgresql.extrair_catalogo(
        host=banco_config.get("host", "localhost"),
        porta=banco_config.get("porta", 5432),
        banco=banco_config.get("banco", "postgres"),
        usuario=banco_config.get("usuario", "assistente_ad"),
        executavel=banco_config.get("psql"),
    )
    destino_banco = caminho_local(
        configuracao.get("catalogo_banco", PADRAO_CATALOGO_BANCO)
    )
    postgresql.salvar_catalogo(catalogo_banco, destino_banco)
    pasta_relatorios = caminho_local(configuracao.get("relatorios", "relatorios"))
    resultados = []

    lote = []
    for pasta_config in pastas:
        detalhe = inventario["detalhes"].get(pasta_config["nome"])
        if detalhe is None:
            raise ValueError(
                f"Inventário indisponível para {pasta_config['nome']}."
            )
        inventario_pasta = detalhe["inventario"]
        modelos = {
            modelo["caminho"]: modelo
            for modelo in detalhe.get("modelos", [])
        }
        baseline = modelos.get(inventario_pasta.get("baseline_arquivo"))
        elaboracao = modelos.get(inventario_pasta.get("elaboracao_arquivo"))
        catalogo_baseline = (
            baseline.get("catalogo")
            if baseline and isinstance(baseline.get("catalogo"), dict)
            else None
        )
        catalogo_elaboracao = (
            elaboracao.get("catalogo")
            if elaboracao and isinstance(elaboracao.get("catalogo"), dict)
            else None
        )
        if catalogo_baseline is None and catalogo_elaboracao is None:
            resultados.append({
                "pasta": pasta_config["nome"],
                "status": "SEM_CATALOGO",
                "situacao_leitura": inventario_pasta.get(
                    "situacao_leitura",
                    "INDEFINIDA",
                ),
            })
            continue

        relatorio = comparar_catalogos_detalhados(
            pasta_config["nome"],
            catalogo_baseline,
            catalogo_elaboracao,
            catalogo_banco,
            owners_em_elaboracao=configuracao.get("owners_em_elaboracao"),
            classificacoes_schemas=classificacoes,
        )
        selecionado = inventario_pasta.get("modelo_selecionado")
        relatorio["identificacao"] = {
            **inventario_pasta,
            "modelo_selecionado": selecionado,
            "categoria": pasta_config["categoria"],
            "finalidade": pasta_config["finalidade"],
        }
        caminho_json, caminho_csv = exportar_comparacao_estrutural(
            relatorio,
            pasta_relatorios,
        )
        if inventario_pasta.get("situacao_leitura") == "OK":
            lote.append(relatorio)
        painel = None
        if usa_painel(pasta_config["nome"]):
            if inventario_pasta.get("situacao_leitura") == "FALHA":
                print("Oferta: falha no inventário. Painel não gerado.")
            else:
                painel = gerar_painel(caminho_json)
        resultados.append({
            "pasta": pasta_config["nome"],
            "status": "GERADO",
            "situacao_leitura": inventario_pasta.get(
                "situacao_leitura",
                "INDEFINIDA",
            ),
            "modalidades": relatorio["modalidades"],
            "diferencas": relatorio["quantidade_diferencas"],
            "nao_avaliadas": relatorio["quantidade_nao_avaliadas"],
            "nao_aplicaveis": relatorio["quantidade_nao_aplicaveis"],
            "relatorio_json": str(caminho_json),
            "relatorio_csv": str(caminho_csv),
            "painel_html": str(painel) if painel else None,
        })
    if pasta_alvo is None and lote:
        resumo = consolidar(lote, {s["nome"] for s in catalogo_banco["schemas"]})
        resumo["nao_processados"] = sorted({p["nome"] for p in pastas} - set(resumo["modelos"]))
        resumo["relatorios"] = [Path(r["relatorio_json"]).name for r in resultados
                                 if r["pasta"] in resumo["modelos"]]
        destino = pasta_relatorios / f"consolidado_estrutural_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
        salvar_json_atomico(resumo, destino)
        print(f"Consolidado: {destino}")
    return resultados


def executar_conhecimento(argumentos):
    from componentes.conhecimento import produzir

    config = carregar_configuracao(argumentos.config)
    negocio = [p for p in config["pastas"] if p["categoria"] == "negocio"]
    if not negocio:
        raise ValueError("Não há modelos de negócio configurados.")
    # Seleção oficial em memória. Não atualiza os arquivos do inventário operacional.
    estado = _carregar_estado(caminho_local(config.get("estado", PADRAO_ESTADO)))
    inventario = _gerar_inventario({**config, "pastas": negocio}, estado)
    modelos = {}
    for nome, detalhe in inventario["detalhes"].items():
        info = detalhe["inventario"]
        selecionado = next((m for m in detalhe["modelos"]
                            if m["caminho"] == info["modelo_selecionado"]), None)
        if info["situacao_leitura"] != "OK" or not selecionado or not selecionado["catalogo"]["tabelas"]:
            raise ValueError(f"Seleção incompleta em {nome}. Catálogo anterior preservado.")
        modelos[nome] = selecionado["catalogo"]
    destino, resumo = produzir(
        modelos, carregar_classificacoes_schemas(argumentos.classificacao_schemas),
        config.get("owners_em_elaboracao"), caminho_local(config.get("relatorios", "relatorios")),
        BASE_DIR / "config_local", salvar_json_atomico, argumentos.completo,
    )
    print(f"{resumo['ativas']} tabelas atuais, {resumo['exibidas']} em revisão no relatório.")
    print(f"JSON: {destino}")
    print(f"Excel: {destino.with_suffix('.xlsx')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcomandos = parser.add_subparsers(dest="comando", required=True)
    conhecimento = subcomandos.add_parser("catalogar", help="Diagnostica a função das tabelas dos PDMs de negócio.")
    conhecimento.add_argument("--config", type=Path, default=CONFIG_PADRAO)
    conhecimento.add_argument("--classificacao-schemas", type=Path, default=BASE_DIR / PADRAO_CLASSIFICACAO_SCHEMAS)
    conhecimento.add_argument("--completo", action="store_true", help="Inclui confirmações sem alterações.")
    previa = subcomandos.add_parser("previa-retencao", help="Simula retenção sem excluir arquivos.")
    previa.add_argument("--manter", type=int, required=True, help="Execuções estruturais por modelo.")
    previa.add_argument("--config", type=Path, default=CONFIG_PADRAO)
    inventario_parser = subcomandos.add_parser(
        "inventario",
        help="Atualiza e exibe o inventário e o estado local dos hashes.",
    )
    validar_parser = subcomandos.add_parser(
        "validar",
        help="Valida um microsserviço ou todas as pastas contra PostgreSQL.",
    )
    comparacao_estrutural_parser = subcomandos.add_parser(
        "comparar-estrutural",
        help="Gera comparação física detalhada PDM/PostgreSQL em JSON e CSV.",
    )
    comparacao_estrutural_parser.add_argument(
        "--abrir-painel", action="store_true",
        help="Abre o painel local no navegador padrão após a publicação bem-sucedida.",
    )
    for comando_parser in (
        inventario_parser,
        validar_parser,
        comparacao_estrutural_parser,
    ):
        comando_parser.add_argument("--config", type=Path, default=CONFIG_PADRAO)
    comparacao_estrutural_parser.add_argument(
        "--pasta",
        help="Nome de uma pasta configurada; sem esta opção processa todas.",
    )
    comparacao_estrutural_parser.add_argument(
        "--classificacao-schemas",
        type=Path,
        default=BASE_DIR / PADRAO_CLASSIFICACAO_SCHEMAS,
        help="JSON externo que classifica schemas sem excluir tabelas.",
    )
    validar_parser.add_argument(
        "--pasta",
        help="Nome de uma pasta configurada; sem esta opção valida todas.",
    )
    validar_parser.add_argument(
        "--somente-governanca",
        action="store_true",
        help="Valida regras AD sem consultar o PostgreSQL.",
    )
    validar_parser.add_argument(
        "--baseline",
        type=Path,
        help="Baseline JSON opcional em config_local para uma única pasta.",
    )
    validar_parser.add_argument("--host")
    validar_parser.add_argument("--porta", type=int)
    validar_parser.add_argument("--banco")
    validar_parser.add_argument("--usuario")
    validar_parser.add_argument("--psql", type=Path)
    argumentos = parser.parse_args(argv)
    try:
        if argumentos.comando == "catalogar":
            return executar_conhecimento(argumentos)
        if argumentos.comando == "previa-retencao":
            config = carregar_json(argumentos.config)
            pasta = caminho_local(config.get("relatorios", "relatorios"))
            candidatos = previa_retencao(pasta, argumentos.manter)
            for arquivo in candidatos:
                print(arquivo.name)
            print(f"Simulação: {len(candidatos)} arquivos, {sum(a.stat().st_size for a in candidatos)} bytes. Nada excluído.")
            return 0
        if argumentos.comando == "validar" and argumentos.baseline is not None:
            if argumentos.pasta is None:
                raise ValueError("--baseline exige selecionar uma única pasta com --pasta.")
            raiz_local = (BASE_DIR / "config_local").resolve()
            baseline_path = argumentos.baseline.resolve()
            if not baseline_path.is_relative_to(raiz_local):
                raise ValueError("--baseline deve estar dentro de config_local/.")

        inventario, caminho_inventario = executar_inventario(argumentos.config)
        imprimir_inventario(inventario)
        print(f"\nInventário JSON: {caminho_inventario}")
        if argumentos.comando == "inventario":
            return 2 if any(
                item["situacao_leitura"] == "FALHA"
                for item in inventario["pastas"]
            ) else 0

        configuracao = carregar_configuracao(argumentos.config)
        for chave in ("host", "porta", "banco", "usuario", "psql"):
            if hasattr(argumentos, chave):
                valor = getattr(argumentos, chave)
                if valor is not None:
                    configuracao["postgres"][chave] = valor

        if argumentos.comando == "comparar-estrutural":
            resultados_estruturais = _executar_comparacao_estrutural(
                configuracao,
                inventario,
                argumentos.pasta,
                argumentos.classificacao_schemas,
            )
            for item in resultados_estruturais:
                print(f"\n{item['pasta']}: {item['status']}")
                if item["status"] == "GERADO":
                    for nome, modalidade in item["modalidades"].items():
                        print(
                            f"  {nome}: {modalidade['status']}; "
                            f"{modalidade['quantidade_diferencas']} diferenças; "
                            f"{modalidade['quantidade_nao_avaliadas']} não avaliadas; "
                            f"{modalidade['quantidade_nao_aplicaveis']} não aplicáveis."
                        )
                    print(f"JSON: {item['relatorio_json']}")
                    print(f"CSV: {item['relatorio_csv']}")
                    if item.get("painel_html"):
                        print(f"Painel: {item['painel_html']}")
            painel = publicar_painel(resultados_estruturais)
            print(f"Painel atualizado: {painel}")
            if argumentos.abrir_painel:
                abrir_painel(painel)
            return 0

        if argumentos.somente_governanca:
            resultados_governanca = _executar_governanca(
                configuracao,
                inventario,
                argumentos.pasta,
                argumentos.baseline,
            )
            for item in resultados_governanca:
                print(
                    f"\n{item['pasta']}: {item['modelo']} — "
                    f"{item['governanca']} ocorrências de governança."
                )
                print(f"Relatório Excel: {item['relatorio_excel']}")
                print(f"Relatório JSON: {item['relatorio_json']}")
            erros = any(
                resultado.get("gravidade") == "ERRO"
                and not resultado.get("em_elaboracao")
                for item in resultados_governanca
                for resultado in item["resultados"]
            )
            return 2 if any(
                item["situacao_leitura"] == "FALHA"
                for item in inventario["pastas"]
            ) else 1 if erros else 0

        resultados, caminho_banco = _executar_validacao(
            configuracao,
            inventario,
            argumentos.pasta,
            argumentos.baseline,
        )
        for item in resultados:
            print(
                f"\n{item['pasta']}: {item['modelo']} — "
                f"{item['tabelas']} tabelas, {item['colunas']} colunas; "
                f"{item['divergencias_postgresql']} divergências modelo/PostgreSQL; "
                f"{item['governanca']} ocorrências consolidadas de governança; "
                f"{item['governanca_em_elaboracao']} em elaboração; "
                f"{item['objetos_novos']} novos, {item['objetos_alterados']} alterados, "
                f"{item['objetos_removidos']} removidos contra baseline."
            )
            print(f"Relatório Excel: {item['relatorio_excel']}")
            print(f"Relatório JSON: {item['relatorio_json']}")
        if caminho_banco is not None:
            print(f"Catálogo PostgreSQL (somente leitura): {caminho_banco}")
        return 2 if any(
            item["situacao_leitura"] == "FALHA"
            for item in inventario["pastas"]
        ) else 0
    except (
        OSError,
        UnicodeError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
        ET.ParseError,
    ) as erro:
        print(f"MODELOS001: Não foi possível concluir a operação: {erro}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
