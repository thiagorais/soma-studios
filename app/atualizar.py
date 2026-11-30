"""Atualização pelo próprio app: compara os arquivos instalados com os publicados e baixa só o que mudou."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
URL_PADRAO = "https://raw.githubusercontent.com/thiagorais/soma-studios/main/"
_cache = {"t": 0, "dados": None}


def versao_local():
    try:
        return (BASE / "app" / "VERSAO").read_text().strip()
    except Exception:
        return "1.0.0"


def _tupla(v):
    return tuple(int(x) for x in str(v).split(".") if x.isdigit())


def _url_base():
    try:
        c = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
        return c.get("url_atualizacao") or URL_PADRAO
    except Exception:
        return URL_PADRAO


def _baixar(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "SOMA-Studios", "Cache-Control": "no-cache"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def manifesto(forcar=False):
    if not forcar and _cache["dados"] and time.time() - _cache["t"] < 1800:
        return _cache["dados"]
    dados = json.loads(_baixar(_url_base() + "manifest.json?t=%d" % time.time()))
    _cache.update(t=time.time(), dados=dados)
    return dados


def verificar(forcar=False):
    local = versao_local()
    try:
        m = manifesto(forcar)
    except Exception as e:
        return {"disponivel": False, "local": local, "erro": str(e)[:120]}
    return {"disponivel": _tupla(m["versao"]) > _tupla(local), "local": local, "versao": m["versao"],
            "notas": m.get("notas", [])}


def _sha1(p: Path):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _uv():
    for c in [shutil.which("uv"), str(Path.home() / ".local" / "bin" / ("uv.exe" if os.name == "nt" else "uv"))]:
        if c and Path(c).exists():
            return c
    return None


def aplicar(progresso=lambda txt, f: None):
    """Baixa os arquivos que mudaram, confere cada um e só então substitui. Retorna o resumo."""
    m = manifesto(forcar=True)
    base_url = _url_base()
    mudou = [(rel, sha) for rel, sha in m["arquivos"].items()
             if not (BASE / rel).exists() or _sha1(BASE / rel) != sha]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for i, (rel, sha) in enumerate(mudou):
            progresso(f"Baixando {rel}", i / max(1, len(mudou)) * 0.8)
            dados = _baixar(base_url + urllib.request.quote(rel), timeout=60)
            if hashlib.sha1(dados).hexdigest() != sha:
                raise RuntimeError(f"O arquivo {rel} chegou diferente do esperado. Tente de novo em alguns minutos.")
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_bytes(dados)
        # tudo conferido: agora substitui
        for rel, _ in mudou:
            destino = BASE / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tmp / rel, destino)
    if any(rel == "requirements.txt" for rel, _ in mudou):
        progresso("Atualizando os componentes de IA", 0.85)
        uv = _uv()
        py = sys.executable
        if uv:
            subprocess.run([uv, "pip", "install", "-q", "--python", py, "-r", str(BASE / "requirements.txt")],
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if m.get("pacotes_extra"):
                subprocess.run([uv, "pip", "install", "-q", "--no-deps", "--python", py] + m["pacotes_extra"],
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    (BASE / "app" / "VERSAO").write_text(m["versao"] + "\n")
    progresso("Pronto", 1.0)
    return {"versao": m["versao"], "arquivos": [r for r, _ in mudou]}
