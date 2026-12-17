"""Compatibility entry point for offline governance validation."""
from __future__ import annotations

import sys

from gerenciar_modelos import main as main_gerenciador


def main(argv: list[str] | None = None) -> int:
    argumentos = list(sys.argv[1:] if argv is None else argv)
    if "--somente-governanca" not in argumentos:
        argumentos.insert(0, "--somente-governanca")
    return main_gerenciador(["validar", *argumentos])


if __name__ == "__main__":
    raise SystemExit(main())
