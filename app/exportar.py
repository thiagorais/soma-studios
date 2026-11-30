"""Exportação pronta para DAW (FL Studio, Ableton, Rekordbox...).

- WAV com chunk ACID: o FL Studio (e o Ableton) leem o BPM e a nota raiz direto do arquivo.
- Nomes numerados na ordem das faixas, com BPM e tom (e Camelot, para DJ).
- MIDI dos acordes, alinhado ao áudio, para abrir no piano roll.
"""
import io
import struct
from pathlib import Path

import numpy as np
import soundfile as sf

SUS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BEM = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
BEMOL_MAIOR = {5, 10, 3, 8, 1}
BEMOL_MENOR = {2, 7, 0, 5, 10, 3}

ORDEM = [("vocals", "Voz"), ("instrumental", "Instrumental (sem voz)"), ("drums", "Bateria"), ("bass", "Baixo"),
         ("instrumentos", "Instrumentos"), ("guitar", "Guitarra"), ("piano", "Piano"), ("other", "Outros"),
         ("restante", "Resto da música")]


def usa_bemol(raiz, modo):
    return raiz in (BEMOL_MAIOR if modo == "maior" else BEMOL_MENOR)


def nome_tom(raiz, modo):
    raiz %= 12
    n = (BEM if usa_bemol(raiz, modo) else SUS)[raiz]
    return n + ("m" if modo == "menor" else "")


def camelot(raiz, modo):
    """Roda de Camelot usada por DJs: 8B = C maior, 8A = A menor."""
    rel = raiz % 12 if modo == "maior" else (raiz + 3) % 12
    num = ((rel * 7) % 12 + 7) % 12 + 1
    return f"{num}{'B' if modo == 'maior' else 'A'}"


def fmt_bpm(b):
    return str(int(round(b))) if abs(b - round(b)) < 0.05 else f"{b:.1f}"


def tom_e_bpm(meta):
    """Tom e BPM efetivos (já com as correções feitas pelo usuário)."""
    an = meta.get("analise") or {}
    corr = meta.get("correcao") or {}
    tom = corr.get("tom") or an.get("tom") or {"raiz": 0, "modo": "maior"}
    bpm = corr.get("bpm") or an.get("bpm") or 120.0
    return int(tom["raiz"]), tom["modo"], float(bpm)


def _chunk(tag, dados):
    pad = b"\x00" if len(dados) % 2 else b""
    return tag + struct.pack("<I", len(dados)) + dados + pad


def wav_com_acid(audio, sr, destino, bpm, raiz_midi, subtype="PCM_16"):
    """Grava WAV com o chunk 'acid' (BPM + nota raiz) antes dos dados."""
    buf = io.BytesIO()
    sf.write(buf, audio, sr, format="WAV", subtype=subtype)
    raw = buf.getvalue()
    pos, chunks = 12, []
    while pos + 8 <= len(raw):
        tag, tam = raw[pos:pos + 4], struct.unpack("<I", raw[pos + 4:pos + 8])[0]
        chunks.append((tag, raw[pos + 8:pos + 8 + tam]))
        pos += 8 + tam + (tam % 2)
    frames = len(audio)
    batidas = max(1, int(round(frames / sr * bpm / 60.0)))
    # flags: 0x02 nota raiz válida, 0x04 permite esticar (stretch)
    acid = struct.pack("<IHHfIHHf", 0x02 | 0x04, int(raiz_midi), 0x8000, 0.0, batidas, 4, 4, float(bpm))
    corpo = b"WAVE"
    for tag, dados in chunks:
        if tag == b"data":
            corpo += _chunk(b"acid", acid)
        if tag != b"acid":
            corpo += _chunk(tag, dados)
    Path(destino).write_bytes(b"RIFF" + struct.pack("<I", len(corpo)) + corpo)


def ler_acid(caminho):
    """Lê o chunk acid (para conferência/testes)."""
    raw = Path(caminho).read_bytes()
    i = raw.find(b"acid")
    if i < 0:
        return None
    f, raiz, _, _, beats, den, num, bpm = struct.unpack("<IHHfIHHf", raw[i + 8:i + 32])
    return {"flags": f, "raiz_midi": raiz, "batidas": beats, "compasso": f"{num}/{den}", "bpm": round(bpm, 3)}


# ---------------------------------------------------------------- MIDI
INTERVALOS = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
              "maj7": [0, 4, 7, 11], "sus4": [0, 5, 7], "dim": [0, 3, 6]}


def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def midi_acordes(acordes, bpm, destino, semis=0, nome="Acordes"):
    """Arquivo MIDI com os acordes (baixo na oitava 2, acorde na oitava 4), no BPM da música."""
    tpq = 480
    eventos = []  # (tick, ordem, bytes)
    for a in acordes:
        nomea = a["acorde"]
        if nomea == "N":
            continue
        r = nomea[:2] if len(nomea) > 1 and nomea[1] == "#" else nomea[:1]
        tipo = nomea[len(r):]
        raiz = (SUS.index(r) + semis) % 12
        # alinha à grade de semicolcheia (1/4 de tempo) para o piano roll ficar limpo
        q = tpq // 4
        ini = int(round(a["inicio"] * bpm / 60.0 * tpq / q)) * q
        fim = int(round(a["fim"] * bpm / 60.0 * tpq / q)) * q
        if fim - ini < tpq // 8:
            continue
        notas = [36 + raiz] + [60 + ((raiz + i) % 12) + (12 if (raiz + i) % 12 < 4 else 0)
                               for i in INTERVALOS.get(tipo, [0, 4, 7])]
        for n in notas:
            eventos.append((ini, 1, bytes([0x90, n, 88])))
            eventos.append((fim - 1, 0, bytes([0x80, n, 0])))
    eventos.sort(key=lambda e: (e[0], e[1]))
    trilha = b"\x00\xff\x03" + _vlq(len(nome.encode())) + nome.encode()
    trilha += b"\x00\xff\x51\x03" + int(60_000_000 / bpm).to_bytes(3, "big")
    trilha += b"\x00\xff\x58\x04\x04\x02\x18\x08"
    agora = 0
    for t, _, ev in eventos:
        trilha += _vlq(max(0, t - agora)) + ev
        agora = max(agora, t)
    trilha += b"\x00\xff\x2f\x00"
    dados = b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq) + b"MTrk" + struct.pack(">I", len(trilha)) + trilha
    Path(destino).write_bytes(dados)


# ---------------------------------------------------------------- faixas
def nome_seguro(t):
    return "".join(c for c in t if c not in '<>:"/\\|?*').strip()[:90] or "Musica"


def exportar_faixas(meta, pasta_stems, pasta_saida):
    """Cria 'Título (BPM, Tom Camelot)/' com as faixas numeradas em WAV+ACID e o MIDI dos acordes."""
    import engine
    raiz, modo, bpm = tom_e_bpm(meta)
    tom = nome_tom(raiz, modo)
    cam = camelot(raiz, modo)
    titulo = nome_seguro(meta["titulo"])
    etiqueta = f"{fmt_bpm(bpm)} BPM, {tom} {cam}"
    destino = Path(pasta_saida) / f"{titulo} ({etiqueta})"
    destino.mkdir(parents=True, exist_ok=True)
    primeiro = None
    pedidas = meta.get("exportar")
    n = 0
    for sid, pt in ORDEM:
        if pedidas and sid not in pedidas:
            continue
        p = engine.faixa(pasta_stems, sid)
        if not p.exists():
            continue
        n += 1
        audio, sr = sf.read(str(p), dtype="int16", always_2d=True)
        if sid not in ("instrumental", "restante") and np.abs(audio).max() < 40:  # faixa praticamente vazia
            n -= 1
            continue
        alvo = destino / f"{n:02d} {pt} - {titulo} ({etiqueta}).wav"
        wav_com_acid(audio, sr, alvo, bpm, 48 + raiz)
        primeiro = primeiro or alvo
    acordes = (meta.get("analise") or {}).get("acordes") or []
    if acordes:
        midi_acordes(acordes, bpm, destino / f"00 Acordes - {titulo} ({etiqueta}).mid", nome=f"Acordes {titulo}")
    return destino, primeiro


def exportar_mix(meta, wav_bytes, pasta_saida, semis=0, tempo=1.0, descricao=""):
    """Grava o mix enviado pelo app com ACID no BPM/tom resultantes."""
    raiz, modo, bpm = tom_e_bpm(meta)
    raiz2, bpm2 = (raiz + semis) % 12, bpm * tempo
    tom, cam = nome_tom(raiz2, modo), camelot(raiz2, modo)
    titulo = nome_seguro(meta["titulo"])
    etiqueta = f"{fmt_bpm(bpm2)} BPM, {tom} {cam}"
    destino = Path(pasta_saida) / f"{titulo} ({fmt_bpm(bpm)} BPM, {nome_tom(raiz, modo)} {camelot(raiz, modo)})"
    destino.mkdir(parents=True, exist_ok=True)
    audio, sr = sf.read(io.BytesIO(wav_bytes), dtype="int16", always_2d=True)
    desc = f" - {nome_seguro(descricao)}" if descricao else ""
    alvo = destino / f"Mix{desc} - {titulo} ({etiqueta}).wav"
    wav_com_acid(audio, sr, alvo, bpm2, 48 + raiz2)
    return alvo
