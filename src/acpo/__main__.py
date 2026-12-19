"""Point d'entrée : ``python -m acpo`` ou ``acpo``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from acpo import APP_NAME, OWNER, __version__


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="acpo", description=f"{APP_NAME} — {OWNER}")
    p.add_argument("--version", action="version", version=f"ACPO {__version__}")
    p.add_argument("--check-env", action="store_true",
                   help="Vérifie les dépendances et les solveurs disponibles.")
    p.add_argument("--self-test", action="store_true",
                   help="Exécute l'autotest complet (calculs, solveurs, rapports) sur des "
                        "données de démonstration, dans un dossier temporaire.")
    p.add_argument("--report", metavar="FICHIER",
                   help="Écrit le diagnostic dans ce fichier (utile pour l'exécutable "
                        "Windows, qui n'a pas de console).")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_env:
        from acpo.core.environment import check_environment

        report = check_environment()
        text = report.format()
        if args.report:
            Path(args.report).write_text(text, encoding="utf-8")
        if sys.stdout is not None:  # None dans un exécutable « fenêtré »
            print(text)
        return 0 if report.ok else 1
    if args.self_test:
        from acpo.services.self_test import run_self_test

        st = run_self_test()
        text = st.format()
        if args.report:
            Path(args.report).write_text(text, encoding="utf-8")
        if sys.stdout is not None:
            print(text)
        return 0 if st.ok else 1
    from acpo.ui.app import run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())
