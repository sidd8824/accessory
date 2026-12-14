"""Local, temporary speech processing. No audio, transcripts or embeddings are logged."""
from array import array
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import wave

RATE = 16000
CACHE = Path.home() / ".cache/wingman"
LANGUAGES = ("auto", "mixed", "hi", "en", "bn", "ta", "te", "mr", "gu", "ur",
             "es", "fr", "de", "pt", "ar", "ja", "ko", "zh")


def whisper_paths():
    return (
        Path(os.environ.get("WINGMAN_WHISPER_CLI", CACHE / "whisper.cpp/build/bin/whisper-cli")),
        Path(os.environ.get("WINGMAN_WHISPER_MODEL", CACHE / "ggml-base.bin")),
    )


def models():
    cli, default = whisper_paths()
    if not cli.is_file() or not os.access(cli, os.X_OK):
        return {}
    choices = {"default": default, "base": CACHE / "ggml-base.bin", "small": CACHE / "ggml-small.bin"}
    return {name: path for name, path in choices.items() if path.is_file()}


def speaker_paths():
    folder = Path(os.environ.get("WINGMAN_SPEAKER_DIR", CACHE / "ami-test"))
    cli = next(folder.glob("sherpa-onnx-*/bin/sherpa-onnx-offline-speaker-diarization"), None)
    segmentation = folder / "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
    embedding = folder / "embed.onnx"
    if cli and os.access(cli, os.X_OK) and segmentation.is_file() and embedding.is_file():
        return cli, segmentation, embedding


def samples(audio):
    try:
        with wave.open(io.BytesIO(audio), "rb") as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
                raise ValueError("Use mono, 16-bit, 16 kHz audio.")
            count = source.getnframes()
            if not 0 < count <= RATE * 300:
                raise ValueError("Record between one audio frame and five minutes.")
            data = source.readframes(count)
            if len(data) != count * 2:
                raise ValueError("The recording is incomplete.")
    except (EOFError, wave.Error) as exc:
        raise ValueError("The recording could not be read.") from exc
    pcm = array("h", data)
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm


def windows(pcm, mixed):
    # Cut at the quietest 100 ms near the target, with no dropped or duplicated samples.
    start = 0
    while mixed and len(pcm) - start > 16 * RATE:
        stop = min(range(start + 8 * RATE, start + 14 * RATE, 800),
                   key=lambda i: sum(map(abs, pcm[i-800:i+800])))
        yield start, stop
        start = stop
    yield start, len(pcm)


def warnings(text, language):
    issues = []
    words = text.casefold().split()
    for n in range(1, min(len(words) // 4, 8) + 1):
        if any(words[i:i+4*n] == words[i:i+n] * 4 for i in range(len(words)-4*n+1)):
            issues.append("Repeated phrase")
            break
    if language == "hi" and re.search(r"[\u0600-\u06ff]{3}", text):
        issues.append("Check Hindi script")
    if "\ufffd" in text:
        issues.append("Incomplete character")
    if len(words) > 4 and len(set(words)) <= 2 and not issues:
        issues.append("Limited vocabulary")
    return issues


def decode(raw, offset, duration):
    language = raw["result"]["language"]
    segments = []
    for part in raw["transcription"]:
        text = part["text"].strip()
        if not text or text in ("[BLANK_AUDIO]", "[Silence]"):
            continue
        start = max(0, min(duration, int(part["offsets"]["from"])))
        end = max(start, min(duration, int(part["offsets"]["to"])))
        issues = warnings(text, language)
        probs = [float(t["p"]) for t in part.get("tokens", [])
                 if "p" in t and not t["text"].startswith("[_")]
        # A decoder score is a review hint, never a probability that a fact is true.
        if probs and sum(probs) / len(probs) < 0.45:
            issues.append("Weak speech recognition")
        segments.append(dict(start_ms=start+offset, end_ms=end+offset, text=text,
                             language=language, warnings=issues))
    return segments


def recognize(path, model, language, offset, duration, deadline, preview=False):
    cli, _ = whisper_paths()
    out = path.with_suffix(".json")
    args = [str(cli), "-m", str(model), "-f", str(path), "-l", language,
            "-ojf", "-of", str(path.with_suffix(""))]
    if preview:
        args.extend(["-bs", "1", "-bo", "1", "-nf"])
    for cpu in (False, True):
        out.unlink(missing_ok=True)
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            subprocess.run(args + (["-ng"] if cpu else []), check=True, capture_output=True,
                           timeout=min(remaining, 85))
            # Token fragments may split UTF-8 characters. Use the assembled segment text.
            raw = json.loads(out.read_text(encoding="utf8", errors="replace"))
            return decode(raw, offset, duration)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
            continue
    raise RuntimeError("Local Whisper failed. Try a shorter clip or a different model.")


def identify(turns, start, end):
    # Avoid assigning a whole sentence to one person when it straddles turns.
    cover = {}
    for left, right, speaker in turns:
        overlap = max(0, min(right, end) - max(left, start))
        if overlap:
            cover[speaker] = cover.get(speaker, 0) + overlap
    if not cover or end <= start:
        return "Unclear"
    best = max(cover, key=cover.get)
    if cover[best] < (end-start)*0.75 or sum(cover.values())-cover[best] > (end-start)*0.1:
        return "Mixed / unclear"
    return best


def diarize(path):
    paths = speaker_paths()
    if not paths:
        raise RuntimeError("Speaker models are unavailable.")
    cli, segmentation, embedding = paths
    result = subprocess.run([str(cli), "--segmentation.pyannote-model="+str(segmentation),
                             "--embedding.model="+str(embedding), str(path)],
                            capture_output=True, check=True, timeout=100)
    turns = re.findall(rb"([0-9.]+) -- ([0-9.]+) speaker_(\d+)", result.stdout)
    return [(round(float(a)*1000), round(float(b)*1000), f"Speaker {int(s)+1}") for a,b,s in turns]


def analyze(audio, model="default", language="auto", speakers=False, preview=False):
    started = time.monotonic()
    pcm = samples(audio)
    if language not in LANGUAGES or model not in ("default", "base", "small"):
        raise ValueError("Unsupported model or language.")
    if preview and (speakers or len(pcm) > RATE*12):
        raise ValueError("Live previews accept up to 12 seconds without speaker analysis.")
    choices = models()
    if model not in choices:
        raise RuntimeError("Selected Whisper model is unavailable.")
    deadline = started + (15 if preview else 180)
    segments, notices = [], []
    mixed = language == "mixed"
    with TemporaryDirectory(prefix="wingman-speech-") as folder:
        path = Path(folder) / "clip.wav"
        for start, end in windows(pcm, mixed):
            chunk = pcm[start:end]
            if max(map(abs, chunk)) < 66:
                continue
            if sys.byteorder != "little":
                chunk.byteswap()
            with wave.open(str(path), "wb") as target:
                target.setparams((1, 2, RATE, 0, "NONE", ""))
                target.writeframes(chunk.tobytes())
            args = ("auto" if mixed else language, start//16, (end-start)//16, deadline, preview)
            lines = recognize(path, choices[model], *args)
            if mixed and not preview and any(l["warnings"] for l in lines):
                alternate = "small" if choices[model] == choices.get("base") else "base"
                if alternate in choices and choices[alternate] != choices[model]:
                    try:
                        other = recognize(path, choices[alternate], *args)
                        if other and not any(l["warnings"] for l in other):
                            lines = other
                            notices.append(f"Retried at {start//RATE}s with Whisper {alternate}.")
                    except RuntimeError:
                        notices.append("Alternate model unavailable. Review flagged speech.")
            segments.extend(lines)
        if speakers and segments:
            path.write_bytes(audio)
            try:
                turns = diarize(path)
                if not turns:
                    raise RuntimeError()
                for line in segments:
                    line["speaker"] = identify(turns, line["start_ms"], line["end_ms"])
            except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
                notices.append("Could not separate speakers. Transcript is still available.")
    for i, line in enumerate(segments, 1):
        line["id"] = i
    return {"segments": segments, "notices": notices, "model": choices[model].stem,
            "elapsed_ms": round((time.monotonic()-started)*1000), "duration_ms": len(pcm)//16}
