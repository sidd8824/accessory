"""Compare installed Whisper models on the same local WAV without storing speech."""
import argparse
import json
from pathlib import Path
import unicodedata

from speech import analyze, models


def words(text):
    normalized = unicodedata.normalize("NFC", text).casefold()
    return "".join(" " if unicodedata.category(c).startswith("P") else c for c in normalized).split()


def word_errors(reference, hypothesis):
    """Levenshtein distance in words, preserving script and combining marks."""
    previous = list(range(len(hypothesis) + 1))
    for index, word in enumerate(reference, 1):
        current = [index]
        for j, candidate in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j-1] + (word != candidate)))
        previous = current
    return previous[-1]


def compare(audio, reference, languages, speakers):
    tested = set()
    for key, path in models().items():
        if path in tested:
            continue
        tested.add(path)
        for language in languages:
            row = {"model": path.stem, "mode": language}
            try:
                report = analyze(audio, model=key, language=language, speakers=speakers)
            except RuntimeError as exc:
                yield dict(row, error=str(exc))
                continue
            lines = report["segments"]
            row.update(audio_ms=report["duration_ms"], elapsed_ms=report["elapsed_ms"],
                       languages=sorted({line["language"] for line in lines}),
                       flagged=sum(bool(line["warnings"]) for line in lines),
                       segments=len(lines), notices=report["notices"])
            if speakers:
                row["uncertain_speakers"] = sum(not line.get("speaker", "").startswith("Speaker ")
                                                for line in lines)
            if reference is not None:
                expected = words(reference)
                actual = words(" ".join(line["text"] for line in lines))
                errors = word_errors(expected, actual)
                row["word_errors"] = errors
                row["word_error_rate"] = round(errors / len(expected), 4) if expected else None
            yield row
    if not tested:
        raise RuntimeError("No local Whisper models found.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path, help="16 kHz, mono, 16-bit WAV")
    parser.add_argument("--reference", type=Path, help="UTF-8 human transcript for word-error scoring")
    parser.add_argument("--language", action="append", help="auto, mixed or a supported language code")
    parser.add_argument("--speakers", action="store_true")
    args = parser.parse_args()
    try:
        reference = args.reference.read_text(encoding="utf8") if args.reference else None
        for row in compare(args.wav.read_bytes(), reference, args.language or ["auto"], args.speakers):
            print(json.dumps(row, ensure_ascii=False), flush=True)
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
