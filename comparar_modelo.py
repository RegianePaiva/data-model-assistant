"""Compatibility entry point for centralized model validation."""
from __future__ import annotations

import sys

from gerenciar_modelos import main as main_gerenciador


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    return main_gerenciador(["validar", *argumentos])


if __name__ == "__main__":
    raise SystemExit(main())
