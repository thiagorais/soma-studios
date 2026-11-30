"""BPM por rede neural (DeepRhythm, CNN treinada para tempo de música moderna).

O DeepRhythm só usa o torchaudio para converter amplitude em dB; em vez de instalar
o torchaudio (que precisa bater versão com o torch de cada sistema) criamos esse
pedacinho aqui.
"""
import sys
import types

import torch
from pathlib import Path

PESOS = Path(__file__).resolve().parent / "pesos" / "deeprhythm-0.7.pth"


def _shim_torchaudio():
    if "torchaudio" in sys.modules:
        return
    ta = types.ModuleType("torchaudio")
    tr = types.ModuleType("torchaudio.transforms")

    class AmplitudeToDB(torch.nn.Module):
        def __init__(self, stype="power", top_db=None):
            super().__init__()
            self.mult = 10.0 if stype == "power" else 20.0
            self.top_db = top_db

        def forward(self, x):
            db = self.mult * torch.log10(torch.clamp(x, min=1e-10))
            if self.top_db is not None:
                if db.dim() > 2:
                    m = db.amax(dim=(-2, -1), keepdim=True)
                else:
                    m = db.max()
                db = torch.maximum(db, m - self.top_db)
            return db

    tr.AmplitudeToDB = AmplitudeToDB
    ta.transforms = tr
    sys.modules["torchaudio"] = ta
    sys.modules["torchaudio.transforms"] = tr


_modelo = None


def _carregar():
    global _modelo
    if _modelo is None:
        _shim_torchaudio()
        import deeprhythm.model.predictor as pred
        pred.get_weights = lambda *a, **k: str(PESOS)  # usa os pesos que vêm com o app
        _modelo = pred.DeepRhythmPredictor(device="cpu", quiet=True)
    return _modelo


def bpm_ia(audio, sr=22050):
    """audio: numpy mono em 22050 Hz. Retorna lista [(bpm, prob), ...] dos 5 mais prováveis."""
    try:
        import numpy as np
        m = _carregar()
        from deeprhythm.utils import split_audio, class_to_bpm
        from deeprhythm.audio_proc.hcqm import compute_hcqm
        clips = split_audio(np.asarray(audio, dtype=np.float32), sr)
        x = compute_hcqm(clips.to(device=m.device), *m.specs).permute(0, 3, 1, 2)
        with torch.no_grad():
            p = torch.softmax(m.model(x), dim=1).mean(dim=0)
        top = torch.topk(p, 5)
        return [(float(class_to_bpm(int(c))), float(v)) for v, c in zip(top.values, top.indices)]
    except Exception as e:
        print("DeepRhythm indisponível:", e)
        return []
