"""Motor de separação de faixas.

Pipeline "Máxima qualidade" (padrão):
  1) BS-RoFormer (viperx 1297)  -> voz  +  instrumental   (melhor modelo aberto para voz)
  2) HTDemucs 6 faixas no instrumental -> bateria, baixo, guitarra, piano, outros
Pipeline "Rápida":
  HTDemucs 6 faixas direto na música.
"""
import os
import shutil
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

BASE = Path(__file__).resolve().parent.parent
def _pasta_modelos():
    """Modelos de IA: na pasta do app ou onde o config.json mandar (ex.: SSD externo)."""
    import json
    try:
        p = json.loads((BASE / "config.json").read_text(encoding="utf-8")).get("modelos")
        if p and Path(p).parent.exists():
            Path(p).mkdir(parents=True, exist_ok=True)
            return Path(p)
    except Exception:
        pass
    return BASE / "modelos"


MODELOS_DIR = _pasta_modelos()
MODELOS_DIR.mkdir(exist_ok=True)

MODELO_VOZ = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
MODELO_6S = "htdemucs_6s.yaml"

STEMS = ["vocals", "drums", "bass", "guitar", "piano", "other", "instrumental", "instrumentos", "restante"]

_lock = threading.Lock()  # uma separação por vez (GPU/RAM)


def dispositivo():
    try:
        import torch
        if torch.cuda.is_available():
            return "GPU NVIDIA (" + torch.cuda.get_device_name(0) + ")"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "GPU Apple (Metal)"
    except Exception:
        pass
    return "Processador (CPU) — mais lento"


class _Progresso:
    """Substitui o tqdm dentro do audio-separator para reportar progresso real."""

    def __init__(self, callback):
        self.callback = callback

    def factory(self, *args, **kwargs):
        cb = self.callback
        iterable = args[0] if args else kwargs.get("iterable")

        class T:
            def __init__(self):
                self.it = iterable
                try:
                    self.total = len(iterable)
                except Exception:
                    self.total = kwargs.get("total") or 0
                self.n = 0

            def __iter__(self):
                for x in self.it:
                    yield x
                    self.n += 1
                    if self.total:
                        cb(self.n / self.total)

            def update(self, k=1):
                self.n += k
                if self.total:
                    cb(min(1.0, self.n / self.total))

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        return T()


def _instalar_progresso(callback):
    import audio_separator.separator.architectures.mdxc_separator as mdxc
    p = _Progresso(callback)
    mdxc.tqdm = p.factory
    try:
        import audio_separator.separator.uvr_lib_v5.demucs.apply as dapply
        import audio_separator.separator.uvr_lib_v5.demucs.utils as dutils

        class _Mod:
            tqdm = staticmethod(p.factory)

        dapply.tqdm = _Mod
        dutils.tqdm = _Mod
    except Exception:
        pass


def _tem_gpu():
    try:
        import torch
        return torch.cuda.is_available() or (getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())
    except Exception:
        return False


def _separador(saida: Path, modelo: str):
    from audio_separator.separator import Separator
    import logging
    # Ajustes de velocidade (medidos): overlap 2 no RoFormer = metade das janelas
    # (perda ~0,1 dB, inaudível); 1 passada no Demucs = metade do tempo;
    # meia precisão (autocast) quando há GPU.
    sep = Separator(
        log_level=logging.WARNING,
        model_file_dir=str(MODELOS_DIR),
        output_dir=str(saida),
        output_format="WAV",
        normalization_threshold=0.98,
        use_autocast=bool(_tem_gpu()),
        mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1,
                     "overlap": 2, "pitch_shift": 0},
        demucs_params={"segment_size": "Default", "shifts": 1, "overlap": 0.25, "segments_enabled": True},
    )
    sep.load_model(model_filename=modelo)
    return sep


def _achar(pasta: Path, pedaco: str):
    for f in pasta.iterdir():
        if pedaco.lower() in f.name.lower():
            return f
    return None


OPCOES = ["vocals", "instrumental", "drums", "bass", "instrumentos"]


def plano(escolha, qualidade):
    """Quais modelos rodar para atender o que foi marcado (só o necessário)."""
    precisa_demucs = any(escolha.get(k) for k in ("drums", "bass", "instrumentos"))
    usa_roformer = qualidade == "maxima" and (escolha.get("vocals") or escolha.get("instrumental") or precisa_demucs)
    if not precisa_demucs and qualidade != "maxima":
        precisa_demucs = True  # modo rápido: o Demucs faz a voz também
    etapas = []
    if usa_roformer and precisa_demucs:
        etapas = [["Isolando a voz", "BS-RoFormer", 0, 0.47], ["Separando os instrumentos", "Demucs", 0.47, 0.94]]
    elif usa_roformer:
        etapas = [["Isolando a voz", "BS-RoFormer", 0, 0.94]]
    else:
        etapas = [["Separando as faixas", "Demucs", 0, 0.94]]
    etapas.append(["Lendo acordes, tom e BPM", "", 0.94, 1])
    return usa_roformer, precisa_demucs, etapas


def _ler(p):
    y, sr = sf.read(str(p), dtype="float32", always_2d=True)
    return y, sr


def _somar(partes):
    n = min(len(p) for p in partes)
    return sum(p[:n] for p in partes)


def _gravar(y, sr, destino):
    sf.write(str(destino), np.clip(y, -1.0, 1.0), sr, subtype="PCM_16")


def separar(original: Path, pasta_stems: Path, qualidade: str, escolha: dict, progresso, parcial=lambda: None):
    """Separa só o que foi marcado. Retorna {"mixer": [...], "exportar": [...], "nomes": {...}}.

    O mixer sempre soma a música inteira: as faixas marcadas + uma faixa "resto" com tudo que
    não foi pedido, para dar para tocar completo e mutar o que quiser.
    progresso(etapa, fração) ; parcial() quando voz+instrumental já estão prontos."""
    escolha = {k: bool(escolha.get(k)) for k in OPCOES + ["individual"]}
    if not any(escolha[k] for k in OPCOES):
        escolha["vocals"] = escolha["instrumental"] = True
    usa_rof, usa_dem, _ = plano(escolha, qualidade)
    with _lock:
        pasta_stems = Path(pasta_stems)
        if pasta_stems.exists():
            shutil.rmtree(pasta_stems)
        pasta_stems.mkdir(parents=True)
        tmp = pasta_stems / "_tmp"
        tmp.mkdir()
        comp = {}  # componentes que, somados, dão a música inteira

        fim_rof = 0.47 if usa_dem else 0.94
        if usa_rof:
            rot = "Isolando a voz (BS-RoFormer)"
            progresso(rot, 0.02)
            _instalar_progresso(lambda f: progresso(rot, 0.02 + (fim_rof - 0.02) * f))
            sep = _separador(tmp, MODELO_VOZ)
            sep.separate(str(original), {"Vocals": "voz", "Instrumental": "instrumental"})
            comp["voz"], sr = _ler(_achar(tmp, "voz"))
            inst, _ = _ler(_achar(tmp, "instrumental"))
            if usa_dem:  # libera voz + instrumental para tocar enquanto o resto separa
                _gravar(comp["voz"], sr, pasta_stems / "vocals.wav")
                _gravar(inst, sr, pasta_stems / "instrumental.wav")
                parcial()
            comp["inst"] = inst

        if usa_dem:
            ini = fim_rof if usa_rof else 0.02
            rot = "Separando bateria, baixo e instrumentos (Demucs)"
            progresso(rot, ini)
            _instalar_progresso(lambda f: progresso(rot, ini + (0.94 - ini) * f))
            fonte = tmp / "fonte.wav"
            if usa_rof:
                _gravar(comp["inst"], sr, fonte)
            sep = _separador(tmp, MODELO_6S)
            sep.separate(str(fonte if usa_rof else original), {"Vocals": "d_vocals", "Drums": "d_drums", "Bass": "d_bass",
                                                               "Guitar": "d_guitar", "Piano": "d_piano", "Other": "d_other"})
            for s in ["drums", "bass", "guitar", "piano", "other", "vocals"]:
                comp[s], sr = _ler(_achar(tmp, "d_" + s))
            if usa_rof:
                comp["other"] = _somar([comp["other"], comp.pop("vocals")])  # sobra de voz no instrumental
                comp.pop("inst")
            else:
                comp["voz"] = comp.pop("vocals")

        # ---- monta as faixas pedidas ----
        tem = lambda *ks: all(k in comp for k in ks)
        instr_partes = ["guitar", "piano", "other"] if tem("guitar") else []
        nao_voz = [k for k in comp if k != "voz"]
        mixer, exportar, nomes, usados = [], [], {}, set()

        if escolha["vocals"]:
            _gravar(comp["voz"], sr, pasta_stems / "vocals.wav")
            mixer.append("vocals"); exportar.append("vocals"); usados.add("voz")
        if escolha["instrumental"]:
            _gravar(_somar([comp[k] for k in nao_voz]), sr, pasta_stems / "instrumental.wav")
            exportar.append("instrumental")
        for k in ("drums", "bass"):
            if escolha[k]:
                _gravar(comp[k], sr, pasta_stems / f"{k}.wav")
                mixer.append(k); exportar.append(k); usados.add(k)
        if escolha["instrumentos"] and instr_partes:
            if escolha["individual"]:
                for k in instr_partes:
                    _gravar(comp[k], sr, pasta_stems / f"{k}.wav")
                    mixer.append(k); exportar.append(k)
            else:
                _gravar(_somar([comp[k] for k in instr_partes]), sr, pasta_stems / "instrumentos.wav")
                mixer.append("instrumentos"); exportar.append("instrumentos")
            usados.update(instr_partes)

        if escolha["instrumental"] and not usados - {"voz"}:
            # só voz/instrumental pedidos: o instrumental entra no mixer inteiro
            mixer.append("instrumental")
            usados.update(nao_voz)
        resto = [k for k in comp if k not in usados]
        if resto:
            if set(resto) == set(nao_voz) and "voz" in usados:
                # tudo menos a voz: é o próprio instrumental
                if not (pasta_stems / "instrumental.wav").exists():
                    _gravar(_somar([comp[k] for k in resto]), sr, pasta_stems / "instrumental.wav")
                mixer.append("instrumental")
            elif resto == ["voz"]:
                _gravar(comp["voz"], sr, pasta_stems / "vocals.wav")
                mixer.insert(0, "vocals")
            else:
                # resto = música original menos as faixas escolhidas: a soma volta a ser exatamente a música
                try:
                    orig, sr_o = _ler(original)
                    if sr_o != sr:
                        raise ValueError("taxa diferente")
                    escolhidas = [comp[k] for k in comp if k in usados]
                    n = min(len(orig), *(len(x) for x in escolhidas)) if escolhidas else len(orig)
                    y = orig[:n] - _somar(escolhidas)[:n] if escolhidas else orig
                except Exception:
                    y = _somar([comp[k] for k in resto])
                _gravar(y, sr, pasta_stems / "restante.wav")
                mixer.append("restante")
                nomes["restante"] = "Resto da música"

        shutil.rmtree(tmp, ignore_errors=True)
        for f in pasta_stems.glob("*.wav"):
            if f.stem not in set(mixer) | set(exportar):
                f.unlink()
        progresso("Compactando as faixas (FLAC, sem perda)", 0.945)
        compactar(pasta_stems)
        return {"mixer": mixer, "exportar": exportar, "nomes": nomes}


def compactar(pasta_stems: Path):
    """Converte as faixas WAV em FLAC: mesma qualidade (sem perda), cerca de metade do espaço."""
    for w in sorted(Path(pasta_stems).glob("*.wav")):
        f = w.with_suffix(".flac")
        try:
            dados, sr = sf.read(str(w), dtype="int16", always_2d=True)
            sf.write(str(f), dados, sr, format="FLAC", subtype="PCM_16")
            if sf.info(str(f)).frames == len(dados):
                w.unlink()
            else:
                f.unlink(missing_ok=True)
        except Exception as ex:
            print("Não consegui compactar", w, ex)
            f.unlink(missing_ok=True)


def faixa(pasta_stems: Path, nome: str):
    p = Path(pasta_stems) / f"{nome}.flac"
    return p if p.exists() else Path(pasta_stems) / f"{nome}.wav"
