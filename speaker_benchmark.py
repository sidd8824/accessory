"""Score a bounded excerpt against an aligned, single-meeting RTTM reference."""
import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path

from speech import CACHE, diarize, samples


def score(reference, predicted, duration):
    """Exact speaker-time error with overlap, optimal label mapping and no collar."""
    boundaries = sorted({0, duration} | {t for row in reference + predicted
                                         for t in row[:2] if 0 < t < duration})
    hits = Counter()
    missed = extra = total = paired = 0
    for a, b in zip(boundaries, boundaries[1:]):
        def active(rows):
            return {s for start, end, s in rows if start <= a < end}
        ref, hyp = active(reference), active(predicted)
        dt = b - a
        total += len(ref) * dt
        paired += min(len(ref), len(hyp)) * dt
        missed += max(0, len(ref) - len(hyp)) * dt
        extra += max(0, len(hyp) - len(ref)) * dt
        for h in hyp:
            for r in ref:
                hits[h, r] += dt
    if not total:
        raise ValueError("No reference speech in this window. Check the offset.")
    refs = sorted({r for _, _, r in reference})
    hyps = sorted({h for _, _, h in predicted})
    if len(refs) > 12:
        raise ValueError("Use a meeting excerpt with at most 12 speakers.")

    @lru_cache(None)
    def best(i, used):
        if i == len(hyps):
            return 0
        return max([best(i+1, used)] + [
            hits[hyps[i], r] + best(i+1, used | (1 << j))
            for j, r in enumerate(refs) if not used & (1 << j)])
    confusion = paired - best(0, 0)
    return dict(reference=len(refs), estimated=len(hyps), speech_ms=total, missed_ms=missed,
                extra_ms=extra, confusion_ms=confusion, der=round((missed+extra+confusion)/total, 5))


def reference_turns(path, offset, duration):
    rows = []
    for line in path.read_text().splitlines():
        fields = line.split()
        if fields and fields[0] == "SPEAKER":
            a = round(float(fields[3])*1000) - offset
            b = a + round(float(fields[4])*1000)
            if a < duration and b > 0:
                rows.append((max(a, 0), min(b, duration), fields[7]))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    folder = CACHE / "ami-test"
    parser.add_argument("--wav", type=Path, default=folder / "clip.wav")
    parser.add_argument("--reference", type=Path, default=folder / "ref.rttm")
    parser.add_argument("--offset-ms", type=int, default=55000)
    args = parser.parse_args()
    duration = len(samples(args.wav.read_bytes())) // 16
    print(score(reference_turns(args.reference, args.offset_ms, duration), diarize(args.wav), duration))
