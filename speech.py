"""Local, temporary speech processing. No audio, transcripts or embeddings are logged."""
from array import array
import io
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import select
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


ASR = CACHE / "asr"
ASR_MODELS = {"qwen-0.6b": ASR / "qwen", "qwen-1.7b": ASR / "big"}


def models():
    cli, default = whisper_paths()
    if not cli.is_file() or not os.access(cli, os.X_OK):
        return {}
    choices = {"default": default, "base": CACHE / "ggml-base.bin", "small": CACHE / "ggml-small.bin"}
    choices["turbo"] = CACHE / "ggml-large-v3-turbo-q5_0.bin"
    installed = {name: path for name, path in choices.items() if path.is_file()}
    if os.access(ASR / "env/bin/python", os.X_OK):
        for key, folder in ASR_MODELS.items():
            if (folder / "ready").is_file() and (folder / "model.safetensors").is_file():
                installed[key] = folder
    return installed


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


_worker_lock = threading.Lock()
_worker = None


def _decode_qwen(path, model, language):
    global _worker
    args = [str(ASR / "env/bin/python"), "-I", str(Path(__file__).with_name("asr_worker.py")), str(model)]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    if model != ASR_MODELS["qwen-1.7b"]:
        return subprocess.run(args + [str(path), language], capture_output=True,
                              timeout=150, check=True, env=env).stdout
    if not _worker_lock.acquire(timeout=5):
        raise RuntimeError("Speech engine busy. Retry after the current recording.")
    try:
        for attempt in range(2):
            if _worker is None or _worker.poll() is not None:
                if _worker:
                    _worker.stdin.close()
                    _worker.stdout.close()
                _worker = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.DEVNULL, env=env)
            try:
                _worker.stdin.write((json.dumps([str(path), language]) + "\n").encode())
                _worker.stdin.flush()
                if not select.select([_worker.stdout], [], [], 150)[0]:
                    _worker.kill()
                    _worker.wait()
                    raise TimeoutError()
                line = _worker.stdout.readline()
                if line:
                    return line
            except BrokenPipeError:
                pass
            _worker.wait(timeout=2)
        raise OSError("Speech worker stopped")
    finally:
        _worker_lock.release()


def recognize_qwen(path, model, language, duration):
    try:
        output = _decode_qwen(path, model, language)
        lines = []
        for part in json.loads(output):
            text = part["text"].strip()
            if not text:
                continue
            start = min(duration, max(0, round(part["start"] * 1000)))
            end = min(duration, max(start, round(part["end"] * 1000)))
            lang = part.get("language") or language
            lines.append(dict(text=text, language=lang, start_ms=start, end_ms=end,
                              warnings=warnings(text, lang)))
        return lines
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Local Qwen ASR failed. Try Whisper or a shorter clip.") from exc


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


def analyze(audio, model="default", language="auto", speakers=False, preview=False, *, retry=True):
    started = time.monotonic()
    pcm = samples(audio)
    if language not in LANGUAGES or model not in ("default", "base", "small", "turbo", *ASR_MODELS):
        raise ValueError("Unsupported model or language.")
    if preview and (speakers or len(pcm) > RATE*12):
        raise ValueError("Live previews accept up to 12 seconds without speaker analysis.")
    choices = models()
    if model not in choices:
        raise RuntimeError("Selected speech model is unavailable.")
    deadline = started + (15 if preview else 180)
    segments, notices = [], []
    if preview and model in ASR_MODELS:
        model = "base" if "base" in choices else "default"
    mixed = language == "mixed"
    with TemporaryDirectory(prefix="wingman-speech-") as folder:
        path = Path(folder) / "clip.wav"
        if model in ASR_MODELS and max(map(abs, pcm)) >= 66:
            path.write_bytes(audio)
            segments = recognize_qwen(path, choices[model], language, len(pcm)//16)
        for start, end in (() if model in ASR_MODELS else windows(pcm, mixed)):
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
            if retry and mixed and not preview and any(l["warnings"] for l in lines):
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
        if mixed and re.search(r"[\u0600-\u06ff]{3}", line["text"]):
            line["warnings"].append("Check detected script for mixed speech")
        if re.search(r"\d[\d,]*|हजार|हज़ार|लाख|बजे|thousand|lakh|rupees", line["text"], re.I):
            line["warnings"].append("Verify numbers and times against audio")
    return {"segments": segments, "notices": notices, "model": model if model in ASR_MODELS else choices[model].stem,
            "elapsed_ms": round((time.monotonic()-started)*1000), "duration_ms": len(pcm)//16}


def transcribe_checked(audio, *, model, language, speakers, preview, verify=False):
    """Compare final Qwen speech with Turbo, retaining both original readings."""
    from concurrent.futures import ThreadPoolExecutor
    from speech_facts import values
    options = dict(model=model, language=language, speakers=speakers, preview=preview)
    if not verify or preview or model != "qwen-1.7b" or "turbo" not in models():
        return analyze(audio, **options)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        check = pool.submit(analyze, audio, model="turbo", language=language, retry=False)
        report = analyze(audio, **options)
        try:
            other = check.result()
            if not other["segments"]:
                raise RuntimeError()
        except RuntimeError:
            report["notices"].append("Whisper Turbo unavailable. Check the transcript manually.")
        else:
            report["verification"] = other
            for line in report["segments"]:
                overlap = " ".join(s["text"] for s in other["segments"]
                                   if s["start_ms"] < line["end_ms"] and s["end_ms"] > line["start_ms"])
                missing = values(line["text"]) - values(overlap)
                if missing:
                    line["warnings"].append("Whisper could not confirm " + ", ".join(sorted(missing)))
                if re.search(r"प्रोफेसर|\b(?:professor|dr|mr|ms)\b|[A-Z]{2,}|\w+\s+will\b", line["text"]):
                    line["warnings"].append("Check names and terms against the second transcript")
    report["elapsed_ms"] = round((time.monotonic()-started)*1000)
    return report
