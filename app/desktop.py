"""Abre o SOMA Studios como aplicativo, numa janela própria (sem navegador)."""
import os
import socket
import sys
import threading
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
sys.path.insert(0, str(AQUI))

# sem console (pythonw no Windows / app no Mac): manda os logs para um arquivo
if sys.stdout is None or not sys.stdout.isatty():
    log = open(BASE / "estudio.log", "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = log
    print("\n=== Abrindo", time.strftime("%Y-%m-%d %H:%M:%S"), "===")

PORTA = int(os.environ.get("PORTA", "7860"))
NOME = "SOMA Studios"


def porta_ocupada(p):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", p)) == 0


def ajustar_mac():
    """Nome e ícone corretos no Dock e na barra de menus."""
    try:
        from Foundation import NSBundle
        from AppKit import NSApplication, NSImage
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = NOME
        icone = AQUI / "static" / "icone.png"
        if icone.exists():
            img = NSImage.alloc().initWithContentsOfFile_(str(icone))
            NSApplication.sharedApplication().setApplicationIconImage_(img)
    except Exception as e:
        print("ajuste mac:", e)


class Api:
    """Funções nativas chamadas pela interface (window.pywebview.api...)."""

    def reiniciar(self):
        """Abre uma nova cópia do app (que espera esta fechar) e fecha esta."""
        import subprocess
        import webview
        env = dict(os.environ, SOMA_REINICIO="1")
        exe = sys.executable
        if sys.platform.startswith("win") and exe.lower().endswith("python.exe"):
            exe = exe[:-10] + "pythonw.exe"
        subprocess.Popen([exe, str(AQUI / "desktop.py")], env=env, cwd=str(BASE),
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        webview.windows[0].destroy()
        os._exit(0)

    def escolher_pasta(self):
        import webview
        tipo = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        r = webview.windows[0].create_file_dialog(tipo)
        return r[0] if r else None


def main():
    import webview

    if os.environ.get("SOMA_REINICIO"):
        for _ in range(100):  # espera a versão anterior liberar a porta
            if not porta_ocupada(PORTA):
                break
            time.sleep(0.1)
    if not porta_ocupada(PORTA):
        import uvicorn
        from server import app

        cfg = uvicorn.Config(app, host=os.environ.get("HOST", "127.0.0.1"), port=PORTA,
                             log_level="warning", log_config=None)
        servidor = uvicorn.Server(cfg)
        threading.Thread(target=servidor.run, daemon=True).start()
        for _ in range(200):
            if porta_ocupada(PORTA):
                break
            time.sleep(0.05)

    if sys.platform == "darwin":
        ajustar_mac()

    webview.create_window(
        NOME,
        f"http://127.0.0.1:{PORTA}/?app=1",
        width=1440, height=900, min_size=(980, 660),
        background_color="#151a24", text_select=False, js_api=Api(),
    )
    dados = BASE / "dados-janela"
    dados.mkdir(exist_ok=True)
    webview.start(private_mode=False, storage_path=str(dados))


if __name__ == "__main__":
    main()
