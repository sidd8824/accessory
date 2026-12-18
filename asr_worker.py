"""Offline MLX speech worker. Runs in its own Python environment on Apple Silicon."""
import json
import sys
import wave


def spans(samples):
    """Prefer a sustained quiet gap. Keep every sample, including short final phrases."""
    rate = 16000
    start = quiet = 0
    for i in range(0, len(samples), 320):
        if max(map(abs, samples[i:i+320])) < 800:
            quiet += 320
            continue
        mid = i - quiet // 2
        if quiet >= 3200 and mid - start >= rate * 1.6 and len(samples) - i >= rate:
            yield start, mid
            start = mid
        quiet = 0
    yield start, len(samples)


if __name__ == "__main__":
    import numpy as np
    from mlx_audio.stt.utils import load_model

    model, audio, language = sys.argv[1:]
    decoder = load_model(model)
    with wave.open(audio) as source:
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32)
    segments = []
    for start, end in spans(pcm):
        result = decoder.generate(
            pcm[start:end] / 32768, language=None if language in ("auto", "mixed") else language,
            chunk_duration=24, max_tokens=512,
        )
        for part in result.segments:
            segments.append(dict(part, start=part["start"] + start/16000, end=part["end"] + start/16000))
    print(json.dumps(segments))
