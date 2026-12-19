"""Point d'entrée : ``python -m acpo`` ou ``acpo``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from acpo import APP_NAME, OWNER, __version__


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="acpo", description=f"{APP_NAME} — {OWNER}")
    p.add_argument("--version", action="version", version=f"ACPO {__version__}")
    p.add_argument("--check-env", action="store_true",
                   help="Vérifie les dépendances et les solveurs disponibles.")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_env:
        from acpo.core.environment import check_environment

        report = check_environment()
        print(report.format())
        return 0 if report.ok else 1
    print("L'interface graphique n'est pas encore livrée (Phase 9). "
          "Utilisez --check-env pour diagnostiquer l'environnement.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
