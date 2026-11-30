"""Gera o manifest.json (versão + hash de cada arquivo) para publicar a atualização no GitHub."""
import hashlib, json, sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parent
IGNORAR = {"__pycache__", "biblioteca", "modelos", ".venv", "dados-janela", ".git"}
versao = (RAIZ / "app" / "VERSAO").read_text().strip()
notas = sys.argv[1:] or ["Melhorias e correções."]
arquivos = {}
for p in sorted([RAIZ / "requirements.txt"] + list((RAIZ / "app").rglob("*"))):
    if p.is_file() and not (set(p.relative_to(RAIZ).parts) & IGNORAR) and p.suffix not in (".log", ".pyc"):
        arquivos[p.relative_to(RAIZ).as_posix()] = hashlib.sha1(p.read_bytes()).hexdigest()
m = {"versao": versao, "notas": notas, "arquivos": arquivos,
     "pacotes_extra": ["deeprhythm==0.0.13", "nnaudio==0.3.3"]}
(RAIZ / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
print(f"manifest {versao}: {len(arquivos)} arquivos")
