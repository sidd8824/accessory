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

from audio_checks import NUMBER_WARNING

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


def _whisper_args(paths, model, language):
    cli, _ = whisper_paths()
    args = [str(cli), "-m", str(model), "-l", language, "-ojf"]
    for path in paths:
        args.extend(["-f", str(path), "-of", str(path.with_suffix(""))])
    return args


def _read_whisper(path, offset, duration):
    # Token fragments may split UTF-8 characters. Use the assembled segment text.
    raw = json.loads(path.with_suffix(".json").read_text(encoding="utf8", errors="replace"))
    return decode(raw, offset, duration)


def recognize(path, model, language, offset, duration, deadline, preview=False):
    out = path.with_suffix(".json")
    args = _whisper_args([path], model, language)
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
            return _read_whisper(path, offset, duration)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
            continue
    raise RuntimeError("Local Whisper failed. Try a shorter clip or a different model.")


_worker_lock = threading.Lock()
_worker = None


def _decode_qwen(path, model, language, *, continuous=False, deadline=None):
    global _worker
    args = [str(ASR / "env/bin/python"), "-I", str(Path(__file__).with_name("asr_worker.py")), str(model)]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    if model != ASR_MODELS["qwen-1.7b"]:
        return subprocess.run(args + [str(path), language], capture_output=True,
                              timeout=150, check=True, env=env).stdout
    # Two final imports can overlap while the model is cold. Queue briefly
    # without extending the decode budget or blocking the Whisper preview.
    expires = time.monotonic() + 150
    if deadline is not None:
        expires = min(expires, deadline)
    wait = min(25, max(0, expires - time.monotonic())) if deadline is not None else 25
    if not wait or not _worker_lock.acquire(timeout=wait):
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
                _worker.stdin.write((json.dumps([str(path), language, continuous]) + "\n").encode())
                _worker.stdin.flush()
                if not select.select([_worker.stdout], [], [], max(0, expires - time.monotonic()))[0]:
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


def speaker_evidence(line, turns, pcm):
    """Ignore quiet outer padding, never infer a speaker from neighbouring text."""
    start, end = line["start_ms"], line["end_ms"]
    # Ignore genuinely silent padding in the ASR window, keeping 100 ms
    # of context. Never bridge a gap between two turns.
    while start+200 < end and start < line["start_ms"]+2000 and max(map(abs, pcm[start*16:(start+100)*16]), default=0) < 66:
        start += 100
    while end-200 > start and end > line["end_ms"]-2000 and max(map(abs, pcm[(end-100)*16:end*16]), default=0) < 66:
        end -= 100
    start, end = max(line["start_ms"], start-100), min(line["end_ms"], end+100)
    spans = sorted((max(a, start), min(b, end), label) for a, b, label in turns
                   if max(a, start) < min(b, end))
    line["speaker"] = identify(turns, start, end)
    if not spans:
        line["speaker_issue"] = "no_speech_turn"
        return
    if len({s for _, _, s in spans}) != 1:
        label = line["speaker"]
        if label == "Mixed / unclear":
            line["speaker_issue"] = "multiple"
            return
        # Tiny boundary spillover may still pass identify(). Only compare
        # intervals where the dominant speaker is the sole active voice.
        points = sorted({t for a, b, _ in spans for t in (a, b)})
        clean = [[a, b] for a, b in zip(points, points[1:])
                 if {s for left, right, s in spans if left <= a < right} == {label}]
        if sum(b-a for a, b in clean) >= (end-start)*0.75:
            line["voice_spans"] = clean
        else:
            line["speaker_issue"] = "multiple"
        return
    left, right = spans[0][0], max(b for _, b, _ in spans)
    # A trailing pause can occupy most of the final ASR line. Trim it only
    # when the excluded samples are quiet and there is a real speech turn.
    if line["speaker"] == "Mixed / unclear" and right-left >= 500:
        edges = pcm[max(0, start)*16:left*16] + pcm[right*16:end*16]
        if max(map(abs, edges), default=0) < 330:
            line["speaker"] = identify(turns, left, right)
    if line["speaker"] == "Mixed / unclear":
        line["speaker_issue"] = "coverage"
        return
    line["voice_spans"] = [[a, b] for a, b, _ in spans]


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


def analyze(audio, model="default", language="auto", speakers=False, preview=False, *, retry=True, deadline=None):
    started = time.monotonic()
    pcm = samples(audio)
    if language not in LANGUAGES or model not in ("default", "base", "small", "turbo", *ASR_MODELS):
        raise ValueError("Unsupported model or language.")
    if preview and (speakers or len(pcm) > RATE*12):
        raise ValueError("Live previews accept up to 12 seconds without speaker analysis.")
    choices = models()
    if model not in choices:
        raise RuntimeError("Selected speech model is unavailable.")
    if deadline is None:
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
                    speaker_evidence(line, turns, pcm)
            except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
                notices.append("Could not separate speakers. Transcript is still available.")
    _annotate(segments, mixed)
    return {"segments": segments, "notices": notices, "model": model if model in ASR_MODELS else choices[model].stem,
            "elapsed_ms": round((time.monotonic()-started)*1000), "duration_ms": len(pcm)//16}


def _annotate(segments, mixed):
    for i, line in enumerate(segments, 1):
        line["id"] = i
        if mixed and re.search(r"[\u0600-\u06ff]{3}", line["text"]):
            line["warnings"].append("Check detected script for mixed speech")
        if re.search(r"\d[\d,]*|हजार|हज़ार|लाख|बजे|thousand|lakh|rupees", line["text"], re.I):
            line["warnings"].append(NUMBER_WARNING)


def _batch_recheck(audio, groups, duration, model, language, deadline):
    """Load Turbo once. Each WAV gets independent language detection and timestamps."""
    completed = {}
    with TemporaryDirectory(prefix="wingman-check-") as folder:
        jobs = {}
        for start, end, _, _ in groups:
            if time.monotonic() >= deadline:
                break
            clip = _clip(audio, start, end, duration)
            pcm = samples(clip)
            if max(map(abs, pcm)) < 66:
                completed[start, end] = []
                continue
            path = Path(folder) / f"{len(jobs)}.wav"
            path.write_bytes(clip)
            jobs[path] = (start, end)
        remaining = deadline - time.monotonic()
        if jobs and remaining > 0:
            try:
                subprocess.run(_whisper_args(jobs, model, language), check=True,
                               capture_output=True, timeout=remaining)
            except (OSError, subprocess.SubprocessError):
                # A timeout or later failure can leave earlier results intact.
                pass
            for path, bounds in jobs.items():
                try:
                    lines = _read_whisper(path, 0, bounds[1] - bounds[0])
                    _annotate(lines, False)
                    completed[bounds] = lines
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
    return completed


def _clip(audio, start, end, duration):
    if start == 0 and end == duration:
        return audio
    out = io.BytesIO()
    with wave.open(io.BytesIO(audio), "rb") as source, wave.open(out, "wb") as target:
        source.setpos(start * RATE // 1000)
        target.setparams(source.getparams())
        target.writeframes(source.readframes((end - start) * RATE // 1000))
    return out.getvalue()


def _overlap_review(report, audio, turbo, deadline):
    """Only suggest a missing question. Never infer an answer from another track."""
    lines = report["segments"]
    risky = [line for line in lines if any(w.startswith("Possible missing speech") for w in line["warnings"])]
    if not risky or len(lines) >= 400:
        return
    root = CACHE / "separation"
    python, weights = root / "env/bin/python", root / "conv_tasnet_base_libri2mix.pt"
    if not python.is_file() or not weights.is_file():
        report["notices"].append("Voice separation unavailable. Check overlapping speech.")
        return
    with TemporaryDirectory(prefix="wingman-voices-") as folder:
        path = Path(folder)
        (path / "mixed.wav").write_bytes(audio)
        def run(args):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            subprocess.run(args, timeout=remaining, check=True, capture_output=True)
        run([python, Path(__file__).with_name("separate_voice.py"), path, weights])
        tracks = sorted(path.glob("track*.wav"))
        if len(tracks) != 2:
            return
        run(_whisper_args(tracks, turbo, "en"))
        for track in tracks:
            for part in _read_whisper(track, 0, report["duration_ms"]):
                phrase = part["text"]
                if (part["warnings"] or not re.fullmatch(
                        r"(?:When|What|Why|Where|Who|How|Is|Are|Can|Did|Does|Do) [A-Za-z ',]{4,100}[?]", phrase)
                        or phrase.casefold() in " ".join(l["text"] for l in lines).casefold()
                        or not any(part["start_ms"] < l["end_ms"] and part["end_ms"] > l["start_ms"] for l in risky)):
                    continue
                part.update(id=len(lines)+1, warnings=["Possible question from overlapping voices. Check wording and answer."])
                # Append as an independent review line, never next to a possible reply.
                lines.append(part)
                report["notices"].append("Voice separation found a possible question. Check it against the audio.")
                return


def transcribe_checked(audio, *, model, language, speakers, preview, verify=False):
    """Recheck selected final Qwen passages locally, keeping original timestamps."""
    from audio_checks import CHECK_SECONDS, MAX_CLIP_MS, MAX_CLIPS, compare, review_clips

    started = time.monotonic()
    report = analyze(audio, model=model, language=language, speakers=speakers, preview=preview)
    if not verify or preview or model != "qwen-1.7b":
        return report
    lines = report["segments"]
    duration = report.get("duration_ms", max((s["end_ms"] for s in lines), default=0))
    groups = review_clips(lines, duration)
    if not groups:
        report["notices"].append("Whisper Turbo skipped. No flagged speech to recheck.")
        return report
    turbo = models().get("turbo")
    if turbo is None:
        report["notices"].append("Whisper Turbo unavailable. No speech rechecked.")
        return report

    deadline = time.monotonic() + CHECK_SECONDS
    readings, covered = [], set()
    selected = [g for g in groups if 0 < g[1] - g[0] <= MAX_CLIP_MS][:MAX_CLIPS]
    contextual = (language == "auto" and not speakers and (len(lines) > 1 or duration >= 6000) and duration <= MAX_CLIP_MS
                  and bool({"base", "small"} & models().keys()))
    import meeting_audio
    meeting = (speakers and language in ("auto", "en") and "small" in models()
               and meeting_audio.eligible(lines, duration))
    if contextual or meeting:
        selected = [(0, duration, list(range(len(lines))), 2)]
        groups = selected
    check_language = "auto" if language == "mixed" else language
    if meeting:
        check_language = "en"
    completed = {}
    if len(selected) > 1:
        try:
            completed = _batch_recheck(audio, selected, duration, turbo, check_language, deadline)
        except (ValueError, OSError, wave.Error):
            pass
    for start, end, indices, _ in selected:
        segments = completed.get((start, end))
        if segments is None:
            # Single clip or missing batch output. Retain the normal CPU fallback.
            if time.monotonic() >= deadline:
                continue
            try:
                segments = analyze(_clip(audio, start, end, duration), model="turbo",
                                   language=check_language, retry=False, deadline=deadline)["segments"]
            except (RuntimeError, ValueError, OSError, wave.Error, subprocess.SubprocessError):
                continue
        absolute = [dict(s, start_ms=start+s["start_ms"], end_ms=start+s["end_ms"])
                    for s in segments]
        matched = compare(lines, indices, absolute)
        if matched:
            covered.update(matched)
            readings.extend(absolute)

    targets = {i for _, _, indices, _ in groups for i in indices}
    for i in targets - covered:
        lines[i]["warnings"].append("No Whisper Turbo comparison. Review audio manually.")
    if readings:
        from audio_checks import price_candidates, compare_price
        candidates = list(price_candidates(lines, readings))
        price_pass = None
        # One extra local reading under the existing shared verification deadline.
        if candidates and duration <= 45000 and "small" in models() and time.monotonic() < deadline:
            try:
                extra = analyze(audio, model="small", language=check_language, retry=False,
                                deadline=deadline)["segments"]
                price_pass = extra
                for candidate in candidates:
                    compare_price(candidate, extra)
            except (RuntimeError, ValueError, OSError, wave.Error, subprocess.SubprocessError):
                report["notices"].append("Additional price check unavailable. Review the amount.")
        readings.sort(key=lambda s: s["start_ms"])
        for i, line in enumerate(readings, 1):
            line["id"] = i
        if contextual:
            from speech_consensus import witness_model, reconcile
            model_id = witness_model(lines, readings)
            if model_id in models() and time.monotonic() < deadline:
                try:
                    # Both checks use the same full clip and decoding options.
                    witness = price_pass if model_id == "small" and price_pass is not None else analyze(
                        audio, model=model_id, language=check_language, retry=False, deadline=deadline)["segments"]
                    original = [dict(l, warnings=list(l["warnings"])) for l in lines]
                    chosen = reconcile(lines, readings, witness, model_id)
                    from speech_consensus import context_candidates, verify_context
                    candidates = context_candidates(chosen or lines, witness, bool(chosen))
                    if candidates and len(lines) > 1 and duration <= 24000 and deadline - time.monotonic() > 5:
                        try:
                            if not chosen and model_id == "base" and "small" in models():
                                # The primary task already agrees with Base. Check the
                                # exact Qwen interval in isolation with Whisper Small.
                                for line in candidates[:2]:
                                    start, end = line["start_ms"], line["end_ms"]
                                    if not 500 <= end-start <= 10000 or time.monotonic() >= deadline:
                                        continue
                                    clip = _clip(audio, start, end, duration)
                                    extra = analyze(clip, model="small", language="en", retry=False,
                                                    deadline=deadline)["segments"]
                                    if len(extra) == 1 and not extra[0]["warnings"] and extra[0]["text"] == line["text"]:
                                        line["warnings"].clear()
                                        report["notices"].append("Whisper Small confirmed a disputed line in isolation.")
                            else:
                                with TemporaryDirectory(prefix="wingman-context-") as folder:
                                    path = Path(folder) / "clip.wav"
                                    path.write_bytes(audio)
                                    raw = _decode_qwen(path, ASR_MODELS[model], "en", continuous=True, deadline=deadline)
                                context = " ".join(part["text"].strip() for part in json.loads(raw))
                                if not warnings(context, "en") and verify_context(candidates, context):
                                    report["notices"].append("Checked disputed wording with uninterrupted audio.")
                        except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                            report["notices"].append("Continuous audio check unavailable.")
                    if chosen or any(l["text"] != o["text"] for l, o in zip(lines, original)):
                        report["primary_segments"] = original
                        report["notices"].append(f"Compared with Whisper {model_id.title()}. Review proposed wording.")
                        if chosen:
                            report["segments"] = chosen
                            for i, item in enumerate(chosen, 1):
                                item["id"] = i
                            try:
                                _overlap_review(report, audio, turbo, deadline)
                            except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
                                report["notices"].append("Voice separation failed. Check overlapping speech.")
                except (RuntimeError, ValueError, OSError, wave.Error, subprocess.SubprocessError):
                    report["notices"].append("Additional local reading unavailable.")
        if meeting and time.monotonic() < deadline:
            try:
                small = analyze(audio, model="small", language="en", retry=False, deadline=deadline)["segments"]
                continuous = ""
                if any(re.search(r"\bwill[,]? (?:ah|uh|\w+[.]?$)", l["text"], re.I) for l in lines):
                    with TemporaryDirectory(prefix="wingman-meeting-") as folder:
                        path = Path(folder) / "clip.wav"
                        path.write_bytes(audio)
                        raw = _decode_qwen(path, ASR_MODELS[model], "en", continuous=True, deadline=deadline)
                        continuous = " ".join(part["text"] for part in json.loads(raw))
                proposed = meeting_audio.repair(lines, readings, small, continuous)
                if proposed:
                    report["primary_segments"] = lines
                    report["segments"] = proposed
                    report["notices"].append("Longer readings suggest edits. Verify highlighted names, tasks and dates.")
            except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                report["notices"].append("Longer meeting check unavailable. Review the original lines.")
        report["verification"] = dict(segments=readings, model="turbo", duration_ms=duration,
                                      notices=[], checked_ids=[lines[i].get("id", i+1) for i in sorted(covered)])
    report["notices"].append(
        f"Whisper Turbo compared {len(covered)} of {len(targets)} selected lines "
        f"({len(lines)} total)." + (" Other lines were not checked." if len(covered) < len(lines) else ""))
    report["elapsed_ms"] = round((time.monotonic()-started)*1000)
    return report
