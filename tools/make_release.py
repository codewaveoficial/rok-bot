"""Gera o pacote pronto para distribuir: release/RoKBot_v1.1_win64.zip.

Inclui o executável único, guia rápido, README, licença e config de exemplo.
O exe já é comprimido/otimizado (UPX); entra no zip sem recompressão.

Uso (depois de build.bat / PyInstaller):
    python tools/make_release.py
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.1"
FILES = [
    "RoKBot.exe",
    "COMECE_AQUI.txt",
    "README.md",
    "docs/PLANO_MODULOS.md",
    "LICENSE",
    "config.example.json",
]


def main() -> int:
    missing = [name for name in FILES if not (ROOT / name).exists()]
    if missing:
        print("Arquivos faltando na raiz:", ", ".join(missing))
        print("Gere o executável primeiro: build.bat")
        return 1
    out_dir = ROOT / "release"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"RoKBot_v{VERSION}_win64.zip"
    with zipfile.ZipFile(out, "w") as zf:
        for name in FILES:
            # O exe já é comprimido (UPX/onefile): armazenar direto é mais rápido.
            comp = (
                zipfile.ZIP_STORED
                if name.lower().endswith(".exe")
                else zipfile.ZIP_DEFLATED
            )
            zf.write(ROOT / name, arcname=name, compress_type=comp)
    size_mb = out.stat().st_size / 1_000_000
    print(f"Pacote gerado: {out} ({size_mb:.1f} MB)")
    with zipfile.ZipFile(out) as zf:
        for info in zf.infolist():
            print(
                f"  {info.filename:24s} {info.file_size / 1_000_000:6.1f} MB "
                f"(comprimido {info.compress_size / 1_000_000:.1f} MB)"
            )
    print("Teste rápido: extraia numa pasta limpa e rode RoKBot.exe --doctor --quick")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
