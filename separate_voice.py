"""Optional offline worker. Only loads installed weights, never fetches at runtime."""
from pathlib import Path
import sys
import wave

import numpy as np
import torch
import torchaudio


def separate(folder, weights):
    torch.set_num_threads(2)
    with wave.open(str(folder / "mixed.wav")) as source:
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    model = torchaudio.models.conv_tasnet_base(num_sources=2)
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    model.eval()
    with torch.inference_mode():
        audio = torch.from_numpy(pcm.astype(np.float32) / 32768)
        voices = model(torchaudio.functional.resample(audio, 16000, 8000)[None, None])[0]
        for i, voice in enumerate(voices):
            track = torchaudio.functional.resample(voice, 8000, 16000).numpy()[:len(pcm)]
            peak = np.max(np.abs(track))
            if peak < .01:
                continue
            with wave.open(str(folder / f"track{i}.wav"), "wb") as out:
                out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                out.writeframes((track * (28000 / peak)).astype("<i2").tobytes())


if __name__ == "__main__":
    separate(Path(sys.argv[1]), sys.argv[2])
