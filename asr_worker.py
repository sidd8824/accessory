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


def transcribe(decoder, audio, language, continuous=False):
    import numpy as np
    with wave.open(audio) as source:
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32)
    segments = []
    windows = [(0, len(pcm))] if continuous else spans(pcm)
    for start, end in windows:
        result = decoder.generate(
            pcm[start:end] / 32768, language=None if language in ("auto", "mixed") else language,
            chunk_duration=24, max_tokens=512,
        )
        for part in result.segments:
            segments.append(dict(part, start=part["start"] + start/16000, end=part["end"] + start/16000))
    return segments


if __name__ == "__main__":
    import select
    from mlx_audio.stt.utils import load_model

    decoder = load_model(sys.argv[1])
    if len(sys.argv) == 4:
        print(json.dumps(transcribe(decoder, *sys.argv[2:])))
    else:
        # Keep weights warm briefly. EOF from a stopped server also releases the worker.
        while select.select([sys.stdin], [], [], 90)[0]:
            request = sys.stdin.readline()
            if not request:
                break
            print(json.dumps(transcribe(decoder, *json.loads(request))), flush=True)
