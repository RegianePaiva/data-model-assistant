"""Classificação local de Owners usados para estruturas em elaboração."""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any


OWNERS_EM_ELABORACAO_PADRAO = ("em_elaboracao",)


def carregar_owners_local(caminho: Path) -> list[str] | None:
    if not caminho.is_file():
        return None
    with caminho.open(encoding="utf-8-sig") as arquivo:
        configuracao = json.load(arquivo)
    if not isinstance(configuracao, dict):
        raise ValueError(f"A configuração local precisa ser um objeto JSON: {caminho}")
    owners = configuracao.get("owners_em_elaboracao")
    if owners is None:
        return None
    owners_em_elaboracao_configurados(owners)
    return owners


def normalizar_owner(valor: Any) -> str:
    if not isinstance(valor, str):
        return ""
    texto = unicodedata.normalize("NFKD", valor.casefold().strip())
    texto = "".join(
        caractere for caractere in texto
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")


def owners_em_elaboracao_configurados(
    owners: Iterable[str] | None = None,
) -> frozenset[str]:
    configurados = OWNERS_EM_ELABORACAO_PADRAO if owners is None else owners
    if isinstance(configurados, str):
        raise ValueError("owners_em_elaboracao deve ser uma lista de strings.")
    resultado = set()
    for owner in configurados:
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("Cada Owner em elaboração deve ser uma string não vazia.")
        resultado.add(normalizar_owner(owner))
    return frozenset(resultado)


def owner_em_elaboracao(
    tabela: dict[str, Any] | None,
    owners: Iterable[str] | None = None,
) -> bool:
    if not isinstance(tabela, dict):
        return False
    configurados = owners_em_elaboracao_configurados(owners)
    if not configurados:
        return False
    owner = tabela.get("owner")
    valores = []
    if isinstance(owner, dict):
        valores.extend(
            owner.get(chave)
            for chave in ("codigo", "nome", "object_id", "id_objeto")
        )
    elif isinstance(owner, str):
        valores.append(owner)
    valores.extend(
        tabela.get(chave)
        for chave in ("owner_codigo", "owner_nome", "owner_object_id")
    )
    valores.append(tabela.get("schema"))
    return any(normalizar_owner(valor) in configurados for valor in valores)


def dados_owner(tabela: dict[str, Any]) -> dict[str, Any]:
    owner = tabela.get("owner")
    if isinstance(owner, dict):
        return owner
    return {
        "object_id": tabela.get("owner_object_id"),
        "nome": tabela.get("owner_nome"),
        "codigo": tabela.get("owner_codigo") or tabela.get("schema"),
    }
