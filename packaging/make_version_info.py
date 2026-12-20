"""Écrit le fichier de version Windows (propriétés de ACPO.exe) pour PyInstaller."""

from __future__ import annotations

import sys
from pathlib import Path

from acpo import APP_NAME, OWNER, __version__

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({v}, 0), prodvers=({v}, 0), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040C04B0', [
      StringStruct('CompanyName', '{owner}'),
      StringStruct('FileDescription', '{name}'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', 'ACPO'),
      StringStruct('LegalCopyright', '© {owner}'),
      StringStruct('OriginalFilename', 'ACPO.exe'),
      StringStruct('ProductName', '{name}'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])
  ]
)
"""


def main(out: Path) -> None:
    nums = [int(x) for x in __version__.split(".")[:3]]
    out.write_text(TEMPLATE.format(v=", ".join(map(str, nums)), ver=__version__,
                                   owner=OWNER, name=APP_NAME), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
