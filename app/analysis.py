"""Análise musical: BPM, tom e acordes.

Usa as faixas já separadas: bateria+baixo para o BPM e apenas os instrumentos
harmônicos (baixo, guitarra, piano, outros) para tom e acordes — sem voz e sem
bateria, que atrapalham a leitura harmônica.
"""
from pathlib import Path

import librosa
import numpy as np

SR = 22050
HOP = 512
NOTAS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# perfis de Krumhansl-Schmuckler (Temperley ajustado)
PERFIL_MAIOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
PERFIL_MENOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

# tipos de acorde: (sufixo, intervalos, peso de prior)
TIPOS = [
    ("", [0, 4, 7], 1.00),
    ("m", [0, 3, 7], 1.00),
    ("7", [0, 4, 7, 10], 0.90),
    ("m7", [0, 3, 7, 10], 0.90),
    ("maj7", [0, 4, 7, 11], 0.85),
    ("sus4", [0, 5, 7], 0.80),
    ("dim", [0, 3, 6], 0.75),
]


def _st(pasta, nome):
    """Caminho da faixa: FLAC (padrão novo) ou WAV (bibliotecas antigas)."""
    pasta = Path(pasta)
    f = pasta / f"{nome}.flac"
    return f if f.exists() else pasta / f"{nome}.wav"


def _carregar(caminhos):
    total = None
    for c in caminhos:
        if not Path(c).exists():
            continue
        y, _ = librosa.load(str(c), sr=SR, mono=True)
        if total is None:
            total = y
        else:
            n = min(len(total), len(y))
            total = total[:n] + y[:n]
    return total


def _modelos_acordes():
    nomes, mats, priors = [], [], []
    for raiz in range(12):
        for suf, iv, peso in TIPOS:
            v = np.zeros(12)
            for k, i in enumerate(iv):
                v[(raiz + i) % 12] = 1.0 if k < 3 else 0.7
            v[raiz] += 0.35  # tônica do acorde mais forte
            mats.append(v / np.linalg.norm(v))
            nomes.append(NOTAS[raiz] + suf)
            priors.append(peso)
    nomes.append("N")
    mats.append(np.ones(12) / np.sqrt(12))
    priors.append(0.5)
    return nomes, np.array(mats), np.array(priors)


def _viterbi(scores, troca=0.12):
    """scores: (estados, tempos) -> caminho mais provável com penalidade de troca."""
    S, T = scores.shape
    logp = np.log(np.maximum(scores, 1e-9))
    stay = np.log(1 - troca)
    move = np.log(troca / (S - 1))
    dp = logp[:, 0].copy()
    back = np.zeros((S, T), dtype=np.int32)
    for t in range(1, T):
        melhor = int(np.argmax(dp))
        cand_move = dp[melhor] + move
        cand_stay = dp + stay
        usa_stay = cand_stay >= cand_move
        back[:, t] = np.where(usa_stay, np.arange(S), melhor)
        dp = np.where(usa_stay, cand_stay, cand_move) + logp[:, t]
    caminho = np.zeros(T, dtype=np.int32)
    caminho[-1] = int(np.argmax(dp))
    for t in range(T - 1, 0, -1):
        caminho[t - 1] = back[caminho[t], t]
    return caminho



# perfis de tonalidade (maior, menor): Krumhansl-Kessler, Temperley-Kostka-Payne, Albrecht-Shanahan
PERFIS = [
    (PERFIL_MAIOR, PERFIL_MENOR),
    (np.array([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400]),
     np.array([0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])),
    (np.array([0.238, 0.006, 0.111, 0.006, 0.137, 0.094, 0.016, 0.214, 0.009, 0.080, 0.008, 0.081]),
     np.array([0.220, 0.006, 0.104, 0.123, 0.019, 0.103, 0.012, 0.214, 0.062, 0.022, 0.061, 0.052])),
]


def _pontuar_perfis(perfil, croma_voz=None):
    """24 notas (0-11 maior, 12-23 menor): média das correlações com 3 perfis."""
    out = np.zeros(24)
    for vec, peso in ((perfil, 1.0), (croma_voz, 0.5)):
        if vec is None or not np.any(vec):
            continue
        v = vec / (vec.sum() + 1e-9)
        for pm, pn in PERFIS:
            for r in range(12):
                out[r] += peso * np.corrcoef(v, np.roll(pm, r))[0, 1]
                out[12 + r] += peso * np.corrcoef(v, np.roll(pn, r))[0, 1]
    return out


# função harmônica de cada grau: (intervalo da tônica, tipo base) -> peso
_FUNCOES_MAIOR = {(0, "M"): 2.2, (7, "M"): 1.3, (5, "M"): 1.1, (9, "m"): 0.7, (2, "m"): 0.8, (4, "m"): 0.6,
                  (11, "d"): 0.5, (10, "M"): 0.2}
_FUNCOES_MENOR = {(0, "m"): 2.2, (7, "M"): 1.3, (7, "m"): 0.9, (5, "m"): 1.1, (8, "M"): 0.8, (3, "M"): 0.7,
                  (10, "M"): 0.8, (2, "d"): 0.5, (5, "M"): 0.3}


def _base(acorde):
    import re
    m = re.match(r"^([A-G]#?)(.*)$", acorde)
    if not m:
        return None
    raiz = NOTAS.index(m.group(1))
    suf = m.group(2)
    tipo = "m" if suf.startswith("m") and not suf.startswith("maj") else ("d" if suf == "dim" else "M")
    return raiz, tipo


def _pontuar_por_acordes(acordes):
    """Quanto a sequência de acordes 'funciona' em cada um dos 24 tons."""
    out = np.zeros(24)
    validos = [(a, _base(a["acorde"])) for a in acordes if a["acorde"] != "N"]
    validos = [(a, b) for a, b in validos if b]
    if not validos:
        return out
    total = sum(a["fim"] - a["inicio"] for a, _ in validos)
    for k in range(24):
        tonica, func = k % 12, (_FUNCOES_MAIOR if k < 12 else _FUNCOES_MENOR)
        s = 0.0
        for a, (raiz, tipo) in validos:
            s += (a["fim"] - a["inicio"]) * func.get(((raiz - tonica) % 12, tipo), -0.6)
        s /= total
        # música costuma começar e terminar na tônica
        alvo = (tonica, "M" if k < 12 else "m")
        if validos[-1][1] == alvo:
            s += 0.35
        if validos[0][1] == alvo:
            s += 0.25
        out[k] = s
    return out / (np.abs(out).max() + 1e-9)


def _agrupar_oitavas(cands):
    """Soma probabilidades de BPMs vizinhos (±2) e aplica a preferência humana por ~110 BPM."""
    grupos = []
    for b, p in cands:
        for g in grupos:
            if abs(g["bpm"] - b) <= 2:
                g["p"] += p
                if p > g["pmax"]:
                    g["bpm"], g["pmax"] = b, p
                break
        else:
            grupos.append({"bpm": b, "p": p, "pmax": p})
    for g in grupos:
        g["nota"] = g["p"] * np.exp(-(np.log2(g["bpm"] / 110.0) ** 2) / (2 * 0.5 ** 2))
    return sorted(grupos, key=lambda g: -g["nota"])


def calcular_bpm(ritmo, mix=None):
    """BPM com rede neural (DeepRhythm) ouvindo a bateria+baixo e a música inteira,
    escolha da oitava (metade/dobro) e refinamento pela grade de batidas.
    Retorna (bpm, confiança, alternativas, tempos_das_batidas)."""
    import ritmo_ia
    onset = librosa.onset.onset_strength(y=ritmo, sr=SR, hop_length=HOP)
    cands = ritmo_ia.bpm_ia(ritmo, SR)
    if mix is not None and cands:
        cands += ritmo_ia.bpm_ia(mix, SR)
    if cands:
        grupos = _agrupar_oitavas(cands)
        bpm_ia = grupos[0]["bpm"]
        conf = grupos[0]["nota"] / (sum(g["nota"] for g in grupos) + 1e-9)
    else:  # sem a rede: estimador clássico
        grupos = []
        bpm_ia = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=onset, sr=SR, hop_length=HOP))[0])
        conf = 0.4
        while bpm_ia < 70:
            bpm_ia *= 2
        while bpm_ia > 180:
            bpm_ia /= 2
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=HOP, start_bpm=bpm_ia,
                                       tightness=400, trim=False)
    t = librosa.frames_to_time(beats, sr=SR, hop_length=HOP)
    bpm = bpm_ia
    if len(t) > 8:
        # inclinação da reta (nº da batida x tempo) = período médio exato
        periodo = np.polyfit(np.arange(len(t)), t, 1)[0]
        fino = 60.0 / periodo
        for mult in (1, 2, 0.5):
            if abs(fino * mult - bpm_ia) <= 2.5:
                bpm = fino * mult
                if mult == 2:  # a grade pegou a metade: dobra as batidas
                    t = np.sort(np.concatenate([t, (t[:-1] + t[1:]) / 2]))
                elif mult == 0.5:
                    t = t[::2]
                break
    bpm = round(bpm) if abs(bpm - round(bpm)) < 0.35 else round(bpm, 1)
    alts = []
    for g in grupos[1:]:
        if abs(g["bpm"] - bpm) > 3 and g["p"] > 0.05:
            alts.append(round(g["bpm"]))
    for m in (bpm / 2, bpm * 2):
        if 45 <= m <= 230 and all(abs(m - x) > 3 for x in alts):
            alts.append(round(m, 1) if m % 1 else int(m))
    return float(bpm), float(conf), alts[:3], t


def analisar(pasta_stems: Path, progresso=lambda f: None, fonte=None):
    """Analisa com as faixas que existirem; sem faixas (música só baixada), usa a música inteira (fonte)."""
    pasta_stems = Path(pasta_stems)
    tem = lambda n: _st(pasta_stems, n).exists()
    todas = [s for s in ["vocals", "drums", "bass", "guitar", "piano", "other", "instrumentos", "instrumental", "restante"] if tem(s)]
    completa = fonte if fonte and Path(fonte).exists() else None

    if tem("drums"):
        ritmo = _carregar([_st(pasta_stems, "drums")] + ([_st(pasta_stems, "bass")] if tem("bass") else []))
    else:
        base = next((s for s in ["instrumental", "restante"] if tem(s)), None)
        ritmo = _carregar([_st(pasta_stems, base)]) if base else _carregar([completa])
    harm_partes = [s for s in ["bass", "guitar", "piano", "other", "instrumentos"] if tem(s)]
    if not any(s in harm_partes for s in ["guitar", "piano", "other", "instrumentos"]):
        base = next((s for s in ["instrumental", "restante"] if tem(s)), None)
        extra = _carregar([_st(pasta_stems, base)]) if base else _carregar([completa])
        extra = librosa.effects.harmonic(extra, margin=2)
        if harm_partes:
            h0 = _carregar([_st(pasta_stems, s) for s in harm_partes])
            n0 = min(len(h0), len(extra))
            harm = h0[:n0] + extra[:n0]
        else:
            harm = extra
    else:
        harm = _carregar([_st(pasta_stems, s) for s in harm_partes])
    baixo = _carregar([_st(pasta_stems, "bass")]) if tem("bass") else librosa.effects.harmonic(harm, margin=4)
    duracao = len(harm) / SR
    progresso(0.1)

    # ---------- BPM e batidas ----------
    partes_mix = [s for s in todas if s not in ("instrumental",)] if tem("drums") or tem("restante") else todas
    mix = _carregar([_st(pasta_stems, s) for s in partes_mix]) if partes_mix else _carregar([completa])
    bpm, bpm_conf, candidatos, tempos_batidas = calcular_bpm(ritmo, mix=mix)
    beats = librosa.time_to_frames(tempos_batidas, sr=SR, hop_length=HOP)
    progresso(0.35)

    # ---------- croma ----------
    y_h = librosa.effects.harmonic(harm, margin=3)
    croma = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP, bins_per_octave=36)
    croma_baixo = librosa.feature.chroma_cqt(y=baixo, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("E1"),
                                             n_octaves=3, bins_per_octave=36)
    n = min(croma.shape[1], croma_baixo.shape[1])
    croma, croma_baixo = croma[:, :n], croma_baixo[:, :n]
    energia = librosa.feature.rms(y=harm, hop_length=HOP)[0][:n]
    progresso(0.65)

    # ---------- tom (1ª estimativa: perfis; a final usa também os acordes) ----------
    croma_voz = None
    if (_st(pasta_stems, "vocals")).exists():
        voz = _carregar([_st(pasta_stems, "vocals")])
        if voz is not None and np.sqrt(np.mean(voz ** 2)) > 1e-3:
            cv = librosa.feature.chroma_cqt(y=voz, sr=SR, hop_length=HOP * 4, bins_per_octave=36)
            ev = librosa.feature.rms(y=voz, hop_length=HOP * 4)[0][:cv.shape[1]]
            croma_voz = (cv[:, :len(ev)] * ev).sum(axis=1)
    perfil = (croma * energia).sum(axis=1) + 0.6 * (croma_baixo * energia).sum(axis=1)
    pont_perfil = _pontuar_perfis(perfil, croma_voz)
    k0 = int(np.argmax(pont_perfil))
    tom_raiz, tom_modo = k0 % 12, ("maior" if k0 < 12 else "menor")

    # ---------- acordes (sincronizados à batida, meia batida de resolução) ----------
    if len(beats) > 4:
        meias = []
        for a, b in zip(beats[:-1], beats[1:]):
            meias += [a, (a + b) // 2]
        meias.append(beats[-1])
        bordas = np.unique(np.clip(np.array([0] + meias + [n]), 0, n))
    else:
        bordas = np.arange(0, n, int(SR / HOP / 2))
        bordas = np.append(bordas, n)
    seg_c = librosa.util.sync(croma, bordas, aggregate=np.median)
    seg_b = librosa.util.sync(croma_baixo, bordas, aggregate=np.median)
    seg_e = librosa.util.sync(energia[None, :], bordas, aggregate=np.mean)[0]

    nomes, mats, priors = _modelos_acordes()
    cn = seg_c / (np.linalg.norm(seg_c, axis=0, keepdims=True) + 1e-9)
    sim = mats @ cn  # (estados, segmentos)
    # nota do baixo reforça a tônica
    bn = seg_b / (seg_b.max(axis=0, keepdims=True) + 1e-9)
    for i, nome in enumerate(nomes[:-1]):
        raiz = i // len(TIPOS)
        sim[i] += 0.18 * bn[raiz]
    # diatônicos ao tom recebem leve preferência
    escala = [0, 2, 4, 5, 7, 9, 11] if tom_modo == "maior" else [0, 2, 3, 5, 7, 8, 10]
    escala = {(tom_raiz + s) % 12 for s in escala}
    for i in range(len(nomes) - 1):
        if (i // len(TIPOS)) in escala:
            sim[i] += 0.03
    sim = sim * priors[:, None]
    # silêncio -> N
    limiar = np.percentile(seg_e, 10) * 0.6 + 1e-6
    sim[-1] = np.where(seg_e < limiar, 2.0, 0.55)
    prob = np.exp(sim * 14)
    prob = prob / prob.sum(axis=0, keepdims=True)
    caminho = _viterbi(prob, troca=0.10)
    progresso(0.9)

    tempos_b = librosa.frames_to_time(bordas, sr=SR, hop_length=HOP)
    acordes = []
    for k, est in enumerate(caminho):
        ini, fim = float(tempos_b[k]), float(tempos_b[k + 1]) if k + 1 < len(tempos_b) else duracao
        nome = nomes[est]
        if acordes and acordes[-1]["acorde"] == nome:
            acordes[-1]["fim"] = fim
        else:
            acordes.append({"inicio": ini, "fim": fim, "acorde": nome})
    # remove acordes muito curtos (< 0.35 s) fundindo com o anterior
    limpos = []
    for a in acordes:
        if limpos and a["fim"] - a["inicio"] < 0.35:
            limpos[-1]["fim"] = a["fim"]
        elif limpos and limpos[-1]["acorde"] == a["acorde"]:
            limpos[-1]["fim"] = a["fim"]
        else:
            limpos.append(a)

    # ---------- tom final: perfis + função dos acordes ----------
    pont = pont_perfil / (np.abs(pont_perfil).max() + 1e-9) + 1.2 * _pontuar_por_acordes(limpos)
    ordem = np.argsort(pont)[::-1]
    k = int(ordem[0])
    tom_raiz, tom_modo = k % 12, ("maior" if k < 12 else "menor")
    margem = float(pont[ordem[0]] - pont[ordem[1]])
    k2 = int(ordem[1])
    alternativa = None
    if margem < 0.25:
        alternativa = {"raiz": k2 % 12, "modo": "maior" if k2 < 12 else "menor",
                       "nome": NOTAS[k2 % 12] + ("" if k2 < 12 else "m")}

    progresso(1.0)
    return {
        "bpm": bpm,
        "bpm_confianca": round(bpm_conf, 2),
        "bpm_candidatos": candidatos,
        "tom": {"raiz": tom_raiz, "modo": tom_modo, "nome": NOTAS[tom_raiz] + ("" if tom_modo == "maior" else "m"),
                "confianca": round(min(1.0, margem / 0.6), 2), "alternativa": alternativa},
        "batidas": [round(float(t), 3) for t in tempos_batidas],
        "acordes": [{"inicio": round(a["inicio"], 3), "fim": round(a["fim"], 3), "acorde": a["acorde"]} for a in limpos],
        "duracao": round(duracao, 3),
    }
