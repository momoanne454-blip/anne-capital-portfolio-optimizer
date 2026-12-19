"""Point d'entrée : ``python -m acpo`` ou ``acpo``."""

from __future__ import annotations

import argparse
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
    from acpo.ui.app import run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())
