import json
import os
import queue
import shutil
import sys
import threading
import time
import traceback
import uuid
import webbrowser
import zipfile
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).resolve().parent.parent
CONFIG = BASE / "config.json"


def ler_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gravar_config(**kw):
    c = ler_config()
    c.update(kw)
    CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")


_cfg = ler_config()
BIB = Path(_cfg.get("biblioteca") or BASE / "biblioteca")
BIB_FALTANDO = None
try:
    _raiz = Path(*BIB.parts[:3]) if len(BIB.parts) > 2 and BIB.parts[1] == "Volumes" else Path(BIB.anchor)
    if _cfg.get("biblioteca") and not _raiz.exists():
        raise FileNotFoundError(str(_raiz))
    BIB.mkdir(parents=True, exist_ok=True)
except Exception:  # disco externo desconectado: usa a pasta padrão até ele voltar
    BIB_FALTANDO = str(BIB)
    BIB = BASE / "biblioteca"
    BIB.mkdir(exist_ok=True)
PASTA_SAIDA = Path(_cfg.get("saida") or Path.home() / "Music" / "SOMA Studios")
STATIC = Path(__file__).resolve().parent / "static"

# ffmpeg embutido (baixa uma vez na primeira execução se o PC não tiver)
try:
    if not shutil.which("ffmpeg"):
        import static_ffmpeg
        static_ffmpeg.add_paths()
except Exception as e:  # noqa
    print("Aviso: não consegui preparar o ffmpeg:", e)

import engine  # noqa: E402
import analysis  # noqa: E402
import baixar  # noqa: E402

app = FastAPI(title="SOMA Studios")
fila: "queue.Queue[str]" = queue.Queue()
fila_dl: "queue.Queue[str]" = queue.Queue()
PAUSADO = threading.Event()
_meta_lock = threading.RLock()


def meta_path(mid):
    return BIB / mid / "meta.json"


def ler_meta(mid):
    # leitura e escrita passam pelo mesmo cadeado: no Windows não dá para substituir
    # um arquivo que outra parte do app está lendo naquele instante ("Acesso negado")
    with _meta_lock:
        p = meta_path(mid)
        for tentativa in range(20):
            try:
                if not p.exists():
                    return None
                return json.loads(p.read_text(encoding="utf-8"))
            except (PermissionError, json.JSONDecodeError):
                time.sleep(0.05 * (tentativa + 1))  # antivírus/indexador segurando o arquivo
        return None


def _substituir(origem: Path, destino: Path):
    for tentativa in range(40):
        try:
            os.replace(origem, destino)
            return
        except PermissionError:
            time.sleep(0.05 * (tentativa + 1))
    # último recurso: escreve direto no arquivo
    destino.write_text(origem.read_text(encoding="utf-8"), encoding="utf-8")
    origem.unlink(missing_ok=True)


def salvar_meta(mid, **kw):
    with _meta_lock:
        m = ler_meta(mid)
        if m is None and not meta_path(mid).parent.exists():
            return {}  # música apagada enquanto trabalhava
        m = m or {}
        m.update(kw)
        tmp = meta_path(mid).with_suffix(".tmp")
        tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        _substituir(tmp, meta_path(mid))
        return m


def trabalhador():
    while True:
        mid = fila.get()
        while PAUSADO.is_set():
            time.sleep(0.5)
        m = ler_meta(mid)
        if not m:
            continue
        pasta = BIB / mid
        try:
            inicio = time.time()
            salvar_meta(mid, status="processando", etapa="Carregando modelos de IA", progresso=0.01,
                        inicio_proc=time.time())

            def prog(etapa, f):
                salvar_meta(mid, etapa=etapa, progresso=round(f * 0.94, 4))

            def parcial():
                # voz + instrumental prontos: libera para tocar enquanto separa o resto
                def analisar_rapido():
                    try:
                        r = analysis.analisar(pasta / "stems")
                        salvar_meta(mid, stems=["vocals", "instrumental"], analise=r,
                                    parcial_em=round(time.time() - inicio))
                    except Exception:
                        traceback.print_exc()
                threading.Thread(target=analisar_rapido, daemon=True).start()

            escolha = m.get("escolha") or {k: True for k in engine.OPCOES}
            info = engine.separar(pasta / m["arquivo"], pasta / "stems", m["qualidade"], escolha, prog, parcial)
            salvar_meta(mid, etapa="Lendo acordes, tom e BPM", progresso=0.95)
            res = analysis.analisar(pasta / "stems",
                                    lambda f: salvar_meta(mid, progresso=round(0.95 + 0.05 * f, 4)),
                                    fonte=pasta / m["arquivo"])
            salvar_meta(mid, status="pronto", etapa="Pronto", progresso=1.0, analise=res,
                        stems=info["mixer"], exportar=info["exportar"], nomes=info["nomes"],
                        segundos=round(time.time() - inicio))
            notificar("Faixas separadas", f'{m["titulo"]} está pronta para tocar.')
        except Exception as e:
            traceback.print_exc()
            salvar_meta(mid, status="erro", erro=str(e), etapa_erro="separar")
            notificar("Falha ao separar", m.get("titulo", ""))


def notificar(titulo, texto):
    """Aviso do sistema (canto da tela), para quando o app está minimizado."""
    import subprocess
    t = texto.replace('"', "'")[:180]
    ti = titulo.replace('"', "'")[:80]
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["osascript", "-e", f'display notification "{t}" with title "SOMA Studios" subtitle "{ti}"'])
        elif sys.platform.startswith("win"):
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                  "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                  f"$x.GetElementsByTagName('text')[0].AppendChild($x.CreateTextNode('{ti.replace(chr(39), '')}')) > $null;"
                  f"$x.GetElementsByTagName('text')[1].AppendChild($x.CreateTextNode('{t.replace(chr(39), '')}')) > $null;"
                  "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))")
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        print("notificação:", e)


def _preparar_original(mid):
    """Converte o áudio baixado/enviado para FLAC (toca em qualquer sistema) e lê tom, BPM e acordes."""
    import subprocess
    pasta = BIB / mid
    m = ler_meta(mid)
    src = pasta / m["arquivo"]
    if src.suffix.lower() != ".flac":
        dst = pasta / "original.flac"
        tmp = pasta / "original_conv.flac"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "2", "-ar", "44100",
                            "-c:a", "flac", str(tmp)], capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not tmp.exists():
            raise RuntimeError("Não consegui ler esse arquivo de áudio: " + (r.stderr or "").strip()[-200:])
        src.unlink(missing_ok=True)
        os.replace(tmp, dst)
        salvar_meta(mid, arquivo=dst.name)
        src = dst
    salvar_meta(mid, etapa="Lendo tom, BPM e acordes", progresso=0.5)
    res = analysis.analisar(pasta / "stems", fonte=src)
    import soundfile as _sf
    dur = _sf.info(str(src)).duration
    m = salvar_meta(mid, analise=res, duracao=m.get("duracao") or round(dur, 2))
    if m.get("auto_separar"):
        esc = m.get("escolha") or {k: True for k in engine.OPCOES}
        salvar_meta(mid, escolha=esc, plano=engine.plano(esc, m.get("qualidade", "maxima"))[2],
                    status="fila", etapa="Na fila para separar", progresso=0)
        fila.put(mid)
    else:
        salvar_meta(mid, status="baixado", etapa="Pronta para separar", progresso=1.0)


# ---------------- importar por link ----------------
FONTES = {"youtube": "YouTube", "soundcloud": "SoundCloud", "spotify": "Spotify", "busca": "YouTube", "link": "Link"}


def _limpar_titulo(t):
    import re
    t = re.sub(r"\s*[\(\[][^\)\]]*(official|oficial|video|vídeo|clipe|audio|áudio|lyric|letra|visualizer|4k|hd|hq|remaster)[^\)\]]*[\)\]]", "", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip(" -|") or t


def _baixar_capa(url, pasta):
    if not url:
        return
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        (pasta / "capa.jpg").write_bytes(urllib.request.urlopen(req, timeout=15).read())
    except Exception as e:
        print("capa:", e)


def _resolver(mid):
    m = ler_meta(mid)
    if not m:
        return
    try:
        r = baixar.procurar(m["origem"]["texto"])
        if r["tipo"] == "playlist":
            if not r["urls"]:
                raise ValueError("Essa playlist está vazia ou é privada.")
            # o item atual vira a 1ª música; as outras entram na fila como itens novos
            for u in r["urls"][1:]:
                novo = _criar_item(u, m.get("qualidade"), m.get("auto_separar"), m.get("escolha"))
                salvar_meta(novo, playlist=r["titulo"])
                threading.Thread(target=_resolver_em_fila, args=(novo,), daemon=True).start()
            salvar_meta(mid, origem={"tipo": baixar.plataforma(r["urls"][0]), "texto": r["urls"][0]}, playlist=r["titulo"])
            m = ler_meta(mid)
            r = baixar.procurar(r["urls"][0])
        res = r["resultados"]
        if not res:
            raise ValueError("Não encontrei essa música no YouTube.")
        escolhido = res[0]
        if r["tipo"] == "spotify":
            o = r["original"]
            titulo, artista, capa, dur = o["titulo"], o["artista"], o["capa"], o["duracao"]
        else:
            titulo, artista, capa, dur = _limpar_titulo(escolhido["titulo"]), escolhido["artista"], escolhido["capa"], escolhido["duracao"]
        nome = titulo if (not artista or artista.lower() in titulo.lower() or r["tipo"] in ("youtube", "soundcloud", "busca")) else f"{artista} - {titulo}"
        salvar_meta(mid, titulo=nome, artista=artista, duracao=dur, url_audio=escolhido["url"],
                    versao={"titulo": escolhido["titulo"], "canal": escolhido["canal"], "duracao": escolhido["duracao"]},
                    alternativas=res[:6] if r["tipo"] in ("spotify", "busca") else [],
                    fonte=FONTES.get(r["tipo"], "Link"), status="aguardando", etapa="Aguardando download", progresso=0)
        _baixar_capa(capa, BIB / mid)
        fila_dl.put(mid)
    except Exception as e:
        traceback.print_exc()
        salvar_meta(mid, status="erro", erro=_erro_amigavel(e))


def _erro_amigavel(e):
    t = str(e)
    if "Sign in to confirm" in t or "not a bot" in t:
        return "O YouTube pediu para confirmar que não é robô. Abra o YouTube no navegador (logado) e tente de novo."
    if "Private video" in t or "private" in t.lower():
        return "Esse vídeo é privado."
    if "unavailable" in t.lower() or "not available" in t.lower():
        return "Esse conteúdo não está disponível no seu país ou foi removido."
    if "playlist" in t.lower() and "música só" in t:
        return t
    return t.replace("ERROR: ", "")[:240]


def trabalhador_dl():
    import tempfile
    while True:
        mid = fila_dl.get()
        while PAUSADO.is_set():
            time.sleep(0.5)
        m = ler_meta(mid)
        if not m or m.get("status") != "aguardando":
            continue
        pasta = BIB / mid
        if not m.get("url_audio"):  # arquivo enviado do computador: só prepara
            try:
                salvar_meta(mid, status="preparando", etapa="Preparando o áudio", progresso=0.1)
                _preparar_original(mid)
            except Exception as e:
                traceback.print_exc()
                salvar_meta(mid, status="erro", erro=str(e))
            continue
        try:
            salvar_meta(mid, status="baixando", etapa="Baixando o áudio", progresso=0)
            ultimo = [0.0]

            def prog(f):
                if f - ultimo[0] >= 0.02 or f >= 1:
                    ultimo[0] = f
                    salvar_meta(mid, progresso=round(f, 3))
            # para Spotify/busca: se uma versão falhar, tenta as outras encontradas no YouTube
            urls = [m["url_audio"]] + [a["url"] for a in (m.get("alternativas") or []) if a["url"] != m["url_audio"]][:3]
            ultimo_erro = None
            for url in urls:
                try:
                    with tempfile.TemporaryDirectory(dir=pasta) as tmp:
                        try:
                            arq, info = baixar.baixar(url, tmp, prog)
                        except Exception as e:
                            if "not a bot" not in str(e) and "Sign in" not in str(e):
                                raise
                            try:
                                arq, info = baixar.baixar(url, tmp, prog, cookies=True)
                            except Exception:
                                raise e
                        for velho in pasta.glob("original.*"):
                            velho.unlink()
                        destino = pasta / ("original" + arq.suffix)
                        shutil.move(str(arq), destino)
                    if url != m["url_audio"]:
                        alt = next(a for a in m["alternativas"] if a["url"] == url)
                        salvar_meta(mid, url_audio=url, versao={"titulo": alt["titulo"], "canal": alt["canal"], "duracao": alt["duracao"]})
                    ultimo_erro = None
                    break
                except Exception as e:
                    ultimo_erro = e
                    print("falhou", url, e)
            if ultimo_erro:
                raise ultimo_erro
            if not (pasta / "capa.jpg").exists():
                _baixar_capa(info.get("capa"), pasta)
            if not ler_meta(mid):
                continue
            salvar_meta(mid, arquivo=destino.name, status="preparando", etapa="Preparando o áudio", progresso=0.1,
                        duracao=m.get("duracao") or info.get("duracao"))
            _preparar_original(mid)
        except Exception as e:
            traceback.print_exc()
            if ler_meta(mid):
                salvar_meta(mid, status="erro", erro=_erro_amigavel(e))


def _criar_item(texto, qualidade="maxima", auto=False, escolha=None):
    mid = uuid.uuid4().hex[:10]
    (BIB / mid).mkdir()
    tipo = baixar.plataforma(texto)
    meta_path(mid).write_text(json.dumps({
        "id": mid, "titulo": texto if tipo == "busca" else "Lendo o link…", "arquivo": None, "criado": time.time(),
        "qualidade": "rapida" if qualidade == "rapida" else "maxima",
        "auto_separar": bool(auto), "escolha": escolha,
        "origem": {"tipo": tipo, "texto": texto}, "fonte": FONTES.get(tipo, "Link"),
        "status": "resolvendo", "etapa": "Procurando a música", "progresso": 0}, ensure_ascii=False), encoding="utf-8")
    return mid


_resolver_lock = threading.Lock()


def _resolver_em_fila(mid):
    with _resolver_lock:  # um de cada vez: playlists grandes não sobrecarregam o YouTube
        _resolver(mid)


@app.post("/api/importar")
def importar(dados: dict):
    texto = str(dados.get("texto", "")).strip()
    if not texto:
        raise HTTPException(400, "Cole um link ou digite o nome da música")
    livre = shutil.disk_usage(BIB).free
    if livre < 1.2e9:
        raise HTTPException(507, f"Só restam {livre / 1e9:.1f} GB livres no disco da biblioteca. "
                                 "Libere espaço ou mude a pasta da biblioteca em Preferências.")
    mid = _criar_item(texto, dados.get("qualidade"), dados.get("auto_separar"), dados.get("escolha"))
    threading.Thread(target=_resolver_em_fila, args=(mid,), daemon=True).start()
    return ler_meta(mid)


@app.post("/api/musicas/{mid}/versao")
def trocar_versao(mid: str, dados: dict):
    m = ler_meta(mid)
    if not m:
        raise HTTPException(404)
    if m.get("status") in ("processando", "baixando"):
        raise HTTPException(409, "Espere terminar a etapa atual para trocar a versão")
    alt = next((a for a in m.get("alternativas", []) if a["url"] == dados.get("url")), None)
    if not alt:
        raise HTTPException(400, "Versão não encontrada")
    shutil.rmtree(BIB / mid / "stems", ignore_errors=True)
    for f in (BIB / mid).glob("original.*"):
        f.unlink()
    m.pop("analise", None)
    salvar_meta(mid, url_audio=alt["url"], versao={"titulo": alt["titulo"], "canal": alt["canal"], "duracao": alt["duracao"]},
                status="aguardando", etapa="Aguardando download", progresso=0, stems=None, analise=None, mix=None)
    fila_dl.put(mid)
    return ler_meta(mid)


@app.post("/api/musicas/{mid}/tentar-de-novo")
def tentar_de_novo(mid: str):
    m = ler_meta(mid)
    if not m or m.get("status") != "erro":
        raise HTTPException(409)
    if m.get("etapa_erro") == "separar" and m.get("arquivo"):
        salvar_meta(mid, status="fila", erro=None, etapa_erro=None, progresso=0)
        fila.put(mid)
    elif m.get("url_audio") and not m.get("arquivo"):
        salvar_meta(mid, status="aguardando", erro=None, progresso=0)
        fila_dl.put(mid)
    elif m.get("origem") and not m.get("url_audio"):
        salvar_meta(mid, status="resolvendo", erro=None)
        threading.Thread(target=_resolver_em_fila, args=(mid,), daemon=True).start()
    else:
        salvar_meta(mid, status="fila", erro=None, progresso=0)
        fila.put(mid)
    return ler_meta(mid)


@app.post("/api/fila/pausar")
def pausar_fila(dados: dict):
    if dados.get("pausado"):
        PAUSADO.set()
    else:
        PAUSADO.clear()
    return {"pausado": PAUSADO.is_set()}


@app.get("/capa/{mid}")
def capa(mid: str):
    p = BIB / mid / "capa.jpg"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


@app.on_event("startup")
def iniciar():
    # retoma o que ficou pela metade
    for d in sorted(BIB.iterdir()):
        m = ler_meta(d.name) if d.is_dir() else None
        if m and m.get("status") in ("fila", "processando"):
            salvar_meta(d.name, status="fila", progresso=0, etapa="Na fila")
            fila.put(d.name)
        elif m and m.get("status") in ("aguardando", "baixando", "preparando"):
            salvar_meta(d.name, status="aguardando", progresso=0)
            fila_dl.put(d.name)
        elif m and m.get("status") == "resolvendo":
            threading.Thread(target=_resolver_em_fila, args=(d.name,), daemon=True).start()
    threading.Thread(target=trabalhador, daemon=True).start()
    threading.Thread(target=trabalhador_dl, daemon=True).start()

    def compactar_antigas():
        # bibliotecas da versão anterior: WAV -> FLAC (sem perda, metade do espaço)
        for d in list(BIB.iterdir()):
            m = ler_meta(d.name) if d.is_dir() else None
            if m and m.get("status") == "pronto" and any((d / "stems").glob("*.wav")):
                engine.compactar(d / "stems")
    threading.Thread(target=compactar_antigas, daemon=True).start()


@app.get("/api/status")
def status():
    return {"dispositivo": engine.dispositivo(), "fila": fila.qsize(), "espaco": _espaco(BIB),
            "pausado": PAUSADO.is_set(), "versao": atualizar.versao_local(), "biblioteca_faltando": BIB_FALTANDO}


@app.get("/api/musicas")
def listar():
    itens = []
    for d in BIB.iterdir():
        if d.is_dir():
            m = ler_meta(d.name)
            if m:
                an = m.get("analise") or {}
                corr = m.get("correcao") or {}
                import exportar
                t = corr.get("tom") or an.get("tom")
                tom = f'{exportar.nome_tom(t["raiz"], t["modo"])} ({exportar.camelot(t["raiz"], t["modo"])})' if t else None
                tom_raiz, tom_modo = (t["raiz"], t["modo"]) if t else (None, None)
                m = {k: v for k, v in m.items() if k != "analise"} | {
                    "bpm": corr.get("bpm") or an.get("bpm"), "tom": tom,
                    "duracao": m.get("duracao") or an.get("duracao"),
                    "capa": (d / "capa.jpg").exists(), "tom_raiz": tom_raiz, "tom_modo": tom_modo}
                itens.append(m)
    itens.sort(key=lambda x: x.get("criado", 0), reverse=True)
    return itens


@app.post("/api/musicas")
async def enviar(arquivo: UploadFile = File(...), qualidade: str = Form("maxima"),
                 auto_separar: str = Form(""), escolha: str = Form("")):
    livre = shutil.disk_usage(BIB).free
    if livre < 1.2e9:
        raise HTTPException(507, f"Só restam {livre / 1e9:.1f} GB livres no disco da biblioteca. "
                                 "Libere espaço ou mude a pasta da biblioteca nas configurações.")
    mid = uuid.uuid4().hex[:10]
    pasta = BIB / mid
    pasta.mkdir()
    ext = Path(arquivo.filename or "musica.mp3").suffix.lower() or ".mp3"
    nome = "original" + ext
    with open(pasta / nome, "wb") as f:
        shutil.copyfileobj(arquivo.file, f)
    titulo = Path(arquivo.filename or "Música").stem
    meta_path(mid).write_text(json.dumps({
        "id": mid, "titulo": titulo, "arquivo": nome, "criado": time.time(),
        "qualidade": "rapida" if qualidade == "rapida" else "maxima",
        "auto_separar": auto_separar == "1", "escolha": json.loads(escolha) if escolha else None,
        "status": "aguardando", "etapa": "Preparando o áudio", "progresso": 0}, ensure_ascii=False), encoding="utf-8")
    fila_dl.put(mid)
    return ler_meta(mid)


@app.post("/api/musicas/{mid}/separar")
def separar_musica(mid: str, dados: dict):
    m = ler_meta(mid)
    if not m:
        raise HTTPException(404)
    if m.get("status") not in ("baixado", "pronto", "erro") or not m.get("arquivo") or not (BIB / mid / m["arquivo"]).exists():
        raise HTTPException(409, "Essa música ainda não terminou de baixar")
    esc = {k: bool((dados.get("escolha") or {}).get(k)) for k in engine.OPCOES + ["individual"]}
    if not any(esc[k] for k in engine.OPCOES):
        raise HTTPException(400, "Marque pelo menos uma faixa")
    q = "rapida" if dados.get("qualidade") == "rapida" else "maxima"
    _, _, etapas = engine.plano(esc, q)
    salvar_meta(mid, escolha=esc, qualidade=q, plano=etapas, status="fila", etapa="Na fila para separar",
                progresso=0, stems=None, exportar=None, erro=None)
    fila.put(mid)
    return ler_meta(mid)


@app.get("/api/musicas/{mid}")
def detalhe(mid: str):
    m = ler_meta(mid)
    if not m:
        raise HTTPException(404)
    m["capa_existe"] = (BIB / mid / "capa.jpg").exists()
    return m


@app.patch("/api/musicas/{mid}")
def alterar(mid: str, dados: dict):
    if not ler_meta(mid):
        raise HTTPException(404)
    kw = {}
    if "titulo" in dados:
        kw["titulo"] = str(dados["titulo"])[:120].strip() or "Sem título"
    if isinstance(dados.get("mix"), dict):
        kw["mix"] = dados["mix"]
    if isinstance(dados.get("correcao"), dict):
        kw["correcao"] = dados["correcao"]
    return salvar_meta(mid, **kw)


def _mostrar(p: Path):
    """Abre o Finder/Explorer com o arquivo selecionado."""
    import subprocess
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        elif sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent)])
    except Exception:
        pass


@app.post("/api/musicas/{mid}/salvar-faixas")
def salvar_faixas(mid: str):
    import exportar
    m = ler_meta(mid)
    if not m or not m.get("stems"):
        raise HTTPException(404)
    try:
        PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
        pasta, primeiro = exportar.exportar_faixas(m, BIB / mid / "stems", PASTA_SAIDA)
    except OSError as e:
        raise HTTPException(507, f"Não consegui gravar em {PASTA_SAIDA}: {e}")
    _mostrar(primeiro or pasta)
    return {"pasta": str(pasta)}


@app.post("/api/musicas/{mid}/salvar-mix")
async def salvar_mix(mid: str, arquivo: UploadFile = File(...), semis: int = Form(0),
                     tempo: float = Form(1.0), descricao: str = Form("")):
    import exportar
    m = ler_meta(mid)
    if not m:
        raise HTTPException(404)
    try:
        PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
        alvo = exportar.exportar_mix(m, await arquivo.read(), PASTA_SAIDA, semis, tempo, descricao)
    except OSError as e:
        raise HTTPException(507, f"Não consegui gravar em {PASTA_SAIDA}: {e}")
    _mostrar(alvo)
    return {"arquivo": str(alvo)}


@app.post("/api/abrir-registros")
def abrir_registros():
    alvo = BASE / "estudio.log"
    _mostrar(alvo if alvo.exists() else BASE / "app")
    return {"pasta": str(BASE)}


# ---------------- reanálise ----------------
_reanalise_lock = threading.Lock()


def _reanalisar(mid):
    with _reanalise_lock:
        try:
            salvar_meta(mid, reanalisando=True)
            res = analysis.analisar(BIB / mid / "stems")
            salvar_meta(mid, analise=res, reanalisando=False)
        except Exception as e:
            traceback.print_exc()
            salvar_meta(mid, reanalisando=False, erro_analise=str(e))


@app.post("/api/musicas/{mid}/reanalisar")
def reanalisar(mid: str):
    m = ler_meta(mid)
    if not m or m.get("status") != "pronto":
        raise HTTPException(409, "Só dá para analisar de novo uma música que já terminou de processar")
    threading.Thread(target=_reanalisar, args=(mid,), daemon=True).start()
    return {"ok": True}


@app.post("/api/reanalisar-todas")
def reanalisar_todas():
    ids = [d.name for d in BIB.iterdir() if d.is_dir() and (ler_meta(d.name) or {}).get("status") == "pronto"]

    def todas():
        for mid in ids:
            _reanalisar(mid)
    threading.Thread(target=todas, daemon=True).start()
    return {"total": len(ids)}


# ---------------- configurações ----------------
def _espaco(p: Path):
    try:
        u = shutil.disk_usage(p)
        return {"livre_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
    except Exception:
        return {}


def _tamanho(p: Path):
    try:
        return round(sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e9, 2)
    except Exception:
        return None


@app.get("/api/config")
def ver_config():
    return {"biblioteca": str(BIB), "saida": str(PASTA_SAIDA), "espaco": _espaco(BIB),
            "tamanho_gb": _tamanho(BIB)}


@app.post("/api/config")
def mudar_config(dados: dict):
    global BIB, PASTA_SAIDA
    if dados.get("saida"):
        nova = Path(dados["saida"]).expanduser()
        try:
            nova.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            raise HTTPException(400, f"Não consegui usar essa pasta: {e}")
        PASTA_SAIDA = nova
        gravar_config(saida=str(nova))
    if dados.get("biblioteca"):
        nova = Path(dados["biblioteca"]).expanduser()
        if nova.name.lower() != "soma studios - biblioteca":
            nova = nova / "SOMA Studios - Biblioteca"
        if nova.resolve() != BIB.resolve():
            if any((ler_meta(d.name) or {}).get("status") in ("processando", "fila") for d in BIB.iterdir() if d.is_dir()):
                raise HTTPException(409, "Espere as músicas terminarem de processar para mudar a pasta")
            try:
                nova.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                raise HTTPException(400, f"Não consegui usar essa pasta: {e}")
            if shutil.disk_usage(nova).free < (_tamanho(BIB) or 0) * 1e9 + 2e9:
                raise HTTPException(507, "Não há espaço suficiente nesse disco para levar a biblioteca")
            for d in list(BIB.iterdir()):
                if d.is_dir():
                    shutil.move(str(d), str(nova / d.name))
            BIB = nova
            gravar_config(biblioteca=str(nova))
    return ver_config()


@app.delete("/api/musicas/{mid}")
def apagar(mid: str):
    m = ler_meta(mid)
    if not m:
        raise HTTPException(404)
    if m.get("status") == "processando":
        raise HTTPException(409, "Espere a música terminar de processar para apagar")
    shutil.rmtree(BIB / mid, ignore_errors=True)
    return {"ok": True}


@app.get("/audio/{mid}/{stem}")
def audio(mid: str, stem: str):
    if stem not in engine.STEMS and stem != "original":
        raise HTTPException(404)
    if stem == "original":
        m = ler_meta(mid)
        p = BIB / mid / m["arquivo"]
    else:
        p = engine.faixa(BIB / mid / "stems", stem)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- atualização ----------------
import atualizar  # noqa: E402
_estado_att = {"rodando": False, "etapa": "", "progresso": 0, "erro": None, "feito": None}


@app.get("/api/atualizacao")
def ver_atualizacao(forcar: int = 0):
    r = atualizar.verificar(bool(forcar))
    return r | {"estado": _estado_att}


@app.post("/api/atualizacao")
def aplicar_atualizacao():
    if _estado_att["rodando"]:
        return _estado_att
    if any((ler_meta(d.name) or {}).get("status") in ("processando", "baixando") for d in BIB.iterdir() if d.is_dir()):
        raise HTTPException(409, "Espere as músicas terminarem de baixar e separar para atualizar")

    def rodar():
        _estado_att.update(rodando=True, erro=None, feito=None)
        try:
            r = atualizar.aplicar(lambda txt, f: _estado_att.update(etapa=txt, progresso=f))
            _estado_att.update(feito=r)
        except Exception as e:
            traceback.print_exc()
            _estado_att.update(erro=str(e))
        finally:
            _estado_att["rodando"] = False
    threading.Thread(target=rodar, daemon=True).start()
    return _estado_att


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


if __name__ == "__main__":
    import uvicorn
    porta = int(os.environ.get("PORTA", "7860"))
    host = os.environ.get("HOST", "127.0.0.1")
    if "--sem-navegador" not in sys.argv:
        threading.Timer(2.5, lambda: webbrowser.open(f"http://127.0.0.1:{porta}")).start()
    print(f"\n  SOMA Studios rodando em http://127.0.0.1:{porta}\n  (feche esta janela para desligar)\n")
    uvicorn.run(app, host=host, port=porta, log_level="warning")
