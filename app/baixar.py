"""Importar músicas por link: YouTube, YouTube Music e SoundCloud baixam direto;
Spotify não permite baixar, então lemos o nome e o artista e procuramos a mesma música no YouTube."""
import html
import re
import shutil
import sys
import urllib.request
from pathlib import Path


def plataforma(texto):
    t = texto.strip().lower()
    if not re.match(r"^https?://", t):
        return "busca"
    if "spotify.com" in t or t.startswith("spotify:"):
        return "spotify"
    if "soundcloud.com" in t:
        return "soundcloud"
    if "youtube.com" in t or "youtu.be" in t:
        return "youtube"
    return "link"


def _deno():
    """Caminho do Deno (motor JavaScript que o YouTube exige para liberar o áudio)."""
    try:
        import deno
        return deno.find_deno_bin()
    except Exception:
        return shutil.which("deno")


def _opcoes(extra=None):
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20}
    d = _deno()
    if d:
        o["js_runtimes"] = {"deno": {"path": d}}
    try:
        import static_ffmpeg  # noqa: F401
    except Exception:
        pass
    if shutil.which("ffmpeg"):
        o["ffmpeg_location"] = str(Path(shutil.which("ffmpeg")).parent)
    o.update(extra or {})
    return o


def _item(e):
    thumb = e.get("thumbnail")
    if not thumb and e.get("thumbnails"):
        thumb = e["thumbnails"][-1].get("url")
    return {
        "url": e.get("webpage_url") or e.get("url") or (f"https://www.youtube.com/watch?v={e['id']}" if e.get("id") else None),
        "titulo": e.get("track") or e.get("title") or "Sem título",
        "artista": e.get("artist") or e.get("uploader") or e.get("channel") or "",
        "canal": e.get("channel") or e.get("uploader") or "",
        "duracao": e.get("duration"),
        "capa": thumb,
        "fonte": e.get("extractor_key", "").lower(),
    }


def spotify_info(url):
    """Lê título, artista, duração e capa da página pública da faixa."""
    if "/track/" not in url and not url.startswith("spotify:track:"):
        raise ValueError("Cole o link de uma música do Spotify (não de álbum ou playlist).")
    if url.startswith("spotify:track:"):
        url = "https://open.spotify.com/track/" + url.split(":")[-1]
    req = urllib.request.Request(url.split("?")[0], headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pt-BR,pt"})
    pagina = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")

    def meta(nome):
        m = re.search(r'<meta (?:property|name)="' + re.escape(nome) + r'" content="([^"]*)"', pagina)
        return html.unescape(m.group(1)) if m else None

    titulo = meta("og:title")
    desc = meta("og:description") or ""
    artista = desc.split(" · ")[0] if " · " in desc else ""
    if not artista:
        m = re.search(r"by (.+?) \| Spotify", pagina)
        artista = html.unescape(m.group(1)) if m else ""
    dur = meta("music:duration")
    if not titulo:
        raise ValueError("Não consegui ler essa música do Spotify. Confira o link.")
    return {"titulo": titulo, "artista": artista, "duracao": int(dur) if dur and dur.isdigit() else None,
            "capa": meta("og:image")}


def _pontuar(c, titulo, artista, duracao):
    """Escolhe o resultado do YouTube mais parecido com a faixa original."""
    norm = lambda s: re.sub(r"[^a-z0-9 ]", "", (s or "").lower())
    t, a, ct = norm(titulo), norm(artista), norm(c["titulo"] + " " + c["canal"])
    p = 0.0
    p += 3 if t and t in ct else 0
    p += 2 if a and a.split(" ")[0] in ct else 0
    p += 2 if c["canal"].endswith(" - Topic") else 0          # áudio oficial (YouTube Music)
    p += 2 if a and norm(c["canal"]).replace(" topic", "").strip() in (a, a.replace(" ", "")) else 0  # canal do artista
    p -= 1 if re.search(r"lyrics|letra|legendado", ct) else 0
    p += 1 if re.search(r"official audio|áudio oficial|audio", ct) else 0
    p -= 2 if re.search(r"live|ao vivo|cover|karaoke|remix|slowed|sped up|8d|reaction|tutorial", ct) and not re.search(r"live|ao vivo|cover|remix", norm(titulo)) else 0
    if duracao and c["duracao"]:
        dif = abs(c["duracao"] - duracao)
        p += 3 if dif <= 3 else 1.5 if dif <= 10 else -1 if dif > 40 else 0
    return p


def buscar_youtube(consulta, n=6):
    import yt_dlp
    with yt_dlp.YoutubeDL(_opcoes({"extract_flat": True})) as y:
        r = y.extract_info(f"ytsearch{n}:{consulta}", download=False)
    return [_item(e) for e in (r.get("entries") or []) if e]


def procurar(texto):
    """Entrada única: link do YouTube/SoundCloud/Spotify ou o nome da música."""
    import yt_dlp
    tipo = plataforma(texto)
    if tipo == "spotify":
        info = spotify_info(texto.strip())
        cands = buscar_youtube(f"{info['artista']} - {info['titulo']}")
        for c in cands:
            c["nota"] = _pontuar(c, info["titulo"], info["artista"], info["duracao"])
        cands.sort(key=lambda c: -c["nota"])
        return {"tipo": "spotify", "original": info, "resultados": cands}
    if tipo == "busca":
        return {"tipo": "busca", "resultados": buscar_youtube(texto)}
    with yt_dlp.YoutubeDL(_opcoes({"extract_flat": "in_playlist"})) as y:
        e = y.extract_info(texto.strip(), download=False)
    if e.get("_type") == "playlist":
        itens = [x for x in (e.get("entries") or []) if x]
        urls = [x.get("url") or x.get("webpage_url") for x in itens][:50]
        if tipo == "youtube":
            urls = [u if u.startswith("http") else f"https://www.youtube.com/watch?v={u}" for u in urls if u]
        return {"tipo": "playlist", "titulo": e.get("title") or "Playlist", "urls": [u for u in urls if u]}
    return {"tipo": tipo, "resultados": [_item(e)]}


def baixar(url, pasta, progresso=lambda f: None, cookies=False):
    """Baixa só o áudio, na melhor qualidade disponível. Retorna (arquivo, info)."""
    import yt_dlp
    pasta = Path(pasta)

    def gancho(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                progresso(min(1.0, d.get("downloaded_bytes", 0) / total))

    opts = _opcoes({"format": "bestaudio/best", "outtmpl": str(pasta / "original.%(ext)s"),
                    "progress_hooks": [gancho], "retries": 3})
    if not cookies:
        with yt_dlp.YoutubeDL(opts) as y:
            e = y.extract_info(url, download=True)
    else:
        # o YouTube pediu verificação: tenta com a sessão dos navegadores instalados
        erro = None
        for nav in ("firefox", "chrome", "edge", "brave", "safari", "opera"):
            try:
                with yt_dlp.YoutubeDL({**opts, "cookiesfrombrowser": (nav,)}) as y:
                    e = y.extract_info(url, download=True)
                break
            except Exception as ex:
                erro = ex
        else:
            raise erro
    arquivos = [f for f in pasta.glob("original.*") if f.suffix not in (".part", ".ytdl", ".json")]
    if not arquivos:
        raise RuntimeError("O download terminou sem arquivo de áudio.")
    return arquivos[0], _item(e)


if __name__ == "__main__":
    import json
    print(json.dumps(procurar(" ".join(sys.argv[1:])), ensure_ascii=False, indent=1)[:2500])
