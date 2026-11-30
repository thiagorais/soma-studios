"""Cria o ícone do app: 'SOMA Studios.app' no Mac, atalhos na Área de Trabalho e no Menu Iniciar no Windows."""
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
NOME = "SOMA Studios"


def mac():
    destino = Path("/Applications")
    if not os.access(destino, os.W_OK):
        destino = Path.home() / "Applications"
        destino.mkdir(exist_ok=True)
    app = destino / f"{NOME}.app"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir()

    # ícone .icns
    with tempfile.TemporaryDirectory() as t:
        iconset = Path(t) / "AppIcon.iconset"
        iconset.mkdir()
        png = AQUI / "static" / "icone.png"
        for s in (16, 32, 128, 256, 512):
            for esc, suf in ((1, ""), (2, "@2x")):
                subprocess.run(["sips", "-z", str(s * esc), str(s * esc), str(png), "--out",
                                str(iconset / f"icon_{s}x{s}{suf}.png")], capture_output=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o",
                        str(app / "Contents" / "Resources" / "AppIcon.icns")], capture_output=True)

    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({
            "CFBundleName": NOME, "CFBundleDisplayName": NOME,
            "CFBundleIdentifier": "br.soma.studios",
            "CFBundleExecutable": "SOMAStudios", "CFBundleIconFile": "AppIcon",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": "1.0",
            "CFBundleVersion": "2", "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
        }, f)
    exe = app / "Contents" / "MacOS" / "SOMAStudios"
    exe.write_text(
        "#!/bin/bash\n"
        f'cd "{BASE}"\n'
        f'exec "{BASE}/.venv/bin/python" "{BASE}/app/desktop.py"\n', encoding="utf-8")
    exe.chmod(0o755)
    subprocess.run(["touch", str(app)])
    print(f"  App criado em: {app}")
    return app


def windows():
    pyw = BASE / ".venv" / "Scripts" / "pythonw.exe"
    alvo = BASE / "app" / "desktop.py"
    icone = BASE / "app" / "static" / "icone.ico"
    menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    ps = []
    for pasta in ("[Environment]::GetFolderPath('Desktop')", f"'{menu}'"):
        ps.append(
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((" + pasta + ")+'\\" + NOME + ".lnk');"
            f"$s.TargetPath='{pyw}';$s.Arguments='\"{alvo}\"';$s.WorkingDirectory='{BASE}';"
            f"$s.IconLocation='{icone}';$s.Description='Separar faixas, acordes, tom e velocidade';$s.Save();")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "".join(ps)], check=False)
    print("  Atalhos criados na Área de Trabalho e no Menu Iniciar.")


if __name__ == "__main__":
    if sys.platform == "darwin":
        mac()
    elif sys.platform.startswith("win"):
        windows()
