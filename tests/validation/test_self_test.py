from __future__ import annotations

from pathlib import Path

from acpo.__main__ import main


def test_self_test_cli_passes_and_writes_report(tmp_path: Path) -> None:
    out = tmp_path / "autotest.txt"
    assert main(["--self-test", "--report", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "9/9 contrôles réussis" in text and "ÉCHEC" not in text
