"""Baixa os modelos de IA na instalação (uma vez só, ~750 MB)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import shutil
try:
    if not shutil.which("ffmpeg"):
        import static_ffmpeg
        static_ffmpeg.add_paths()
except Exception as e:
    print("Aviso ffmpeg:", e)
import engine
for m in (engine.MODELO_VOZ, engine.MODELO_6S):
    print("  Baixando/conferindo", m, "...", flush=True)
    engine._separador(engine.BASE / "biblioteca", m)
print("\n  Dispositivo detectado:", engine.dispositivo())
print("  Modelos prontos.")
