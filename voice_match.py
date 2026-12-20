"""Experimental, transient voice similarity for review only. No identity or authorization decisions."""
from array import array
import base64
import ctypes as c
import math
import subprocess
import sys

from speech import RATE, samples, speaker_paths


def library():
    paths = speaker_paths()
    if paths:
        folder = paths[0].parents[1] / "lib"
        return next((f for f in (folder / "libsherpa-onnx-c-api.dylib",
                                 folder / "libsherpa-onnx-c-api.so") if f.is_file()), None)


def unit(vector):
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or norm < 1e-8:
        raise ValueError("No clear voice detected.")
    return array("f", (x / norm for x in vector))


def similarity(a, b):
    if len(a) != len(b):
        raise ValueError("Voice model changed. Record a new sample.")
    return sum(x*y for x, y in zip(a, b))


def _worker():
    # Keep the native model and its allocations outside the HTTP server.
    class Config(c.Structure):
        _fields_ = [("model", c.c_char_p), ("threads", c.c_int32),
                    ("debug", c.c_int32), ("provider", c.c_char_p)]

    lib = c.CDLL(str(library()))
    ptr, floats, integer = c.c_void_p, c.POINTER(c.c_float), c.c_int32

    def api(name, result, *args):
        fn = getattr(lib, "SherpaOnnx" + name)
        fn.argtypes, fn.restype = args, result
        return fn

    config = Config(bytes(speaker_paths()[2]), 1, 0, b"cpu")
    model = api("CreateSpeakerEmbeddingExtractor", ptr, c.POINTER(Config))(c.byref(config))
    if not model:
        raise RuntimeError()
    dim = api("SpeakerEmbeddingExtractorDim", integer, ptr)(model)
    if not 0 < dim <= 1024:
        raise RuntimeError()
    for line in sys.stdin.buffer:
        pcm = array("h", base64.b64decode(line))
        wave = array("f", (v / 32768 for v in pcm))
        stream = api("SpeakerEmbeddingExtractorCreateStream", ptr, ptr)(model)
        if not stream:
            raise RuntimeError()
        try:
            api("OnlineStreamAcceptWaveform", None, ptr, integer, floats, integer)(
                stream, RATE, (c.c_float * len(wave)).from_buffer(wave), len(wave))
            api("OnlineStreamInputFinished", None, ptr)(stream)
            if not api("SpeakerEmbeddingExtractorIsReady", integer, ptr, ptr)(model, stream):
                raise ValueError()
            data = api("SpeakerEmbeddingExtractorComputeEmbedding", floats, ptr, ptr)(model, stream)
            if not data:
                raise RuntimeError()
            try:
                print(base64.b64encode(unit(data[:dim])).decode())
            finally:
                api("SpeakerEmbeddingExtractorDestroyEmbedding", None, floats)(data)
        finally:
            api("DestroyOnlineStream", None, ptr)(stream)
    api("DestroySpeakerEmbeddingExtractor", None, ptr)(model)


def vectors(clips):
    if not library():
        raise RuntimeError("Voice matching is unavailable on this Mac.")
    try:
        result = subprocess.run([sys.executable, __file__], timeout=20, check=True,
                                capture_output=True, input=b"".join(base64.b64encode(p)+b"\n" for p in clips))
        rows = [unit(array("f", base64.b64decode(line, validate=True))) for line in result.stdout.splitlines()]
        if len(rows) != len(clips):
            raise ValueError()
        return rows
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError("Could not compare voices. Try again with clear speech.") from exc


def enroll(audio):
    pcm = samples(audio)
    if not 9*RATE <= len(pcm) <= 15*RATE:
        raise ValueError("Speak for 12 seconds.")
    n = len(pcm)//3
    clips = [pcm[i*n:(i+1)*n] for i in range(3)]
    for clip in clips:
        active = sum(max(block)-min(block) > 600 for block in
                     (clip[j:j+1600] for j in range(0, len(clip), 1600)))
        if active < 15 or sum(abs(x) > 32700 for x in clip) > len(clip)*0.03:
            raise ValueError("Speak steadily in a quiet room, without long pauses or clipping.")
    rows = vectors(clips)
    if min(similarity(a, b) for i, a in enumerate(rows) for b in rows[:i]) < 0.42:
        raise ValueError("The three voice samples differ. Try again alone in a quiet room.")
    return base64.b64encode(unit([sum(col) for col in zip(*rows)])).decode()


# Similarity, not a probability or an authentication decision.
MATCH_THRESHOLD = 0.65


def voice_groups(lines, pcm):
    """Pool adjacent same-speaker evidence, excluding pauses and repeated frames."""
    groups = []
    previous = None
    for row in lines:
        row.pop("possible_owner", None)
        row.pop("voice_group", None)
        speaker = row.get("speaker") or ""
        issue = row.get("speaker_issue")
        if issue or not speaker.startswith("Speaker "):
            row["voice_check"] = issue or "unclear"
            previous = None
            continue
        row["voice_check"] = "duration"
        spans = row.get("voice_spans", [[row["start_ms"], row["end_ms"]]])
        clip = array("h")
        left = spans[0][0]
        end = left
        for a, b in spans:
            clip.extend(pcm[max(0, a, end)*16:b*16])
            end = max(end, b)
        if not clip:
            previous = None
            continue
        if (previous and previous[0] == speaker and 0 <= left-previous[1] <= 1000
                and len(groups[-1][1]) + len(clip) <= 20*RATE):
            groups[-1][0].append(row)
            groups[-1][1].extend(clip)
        else:
            groups.append(([row], clip))
        previous = speaker, end
    return groups


def annotate(report, audio, profile):
    """Return review hints only. A long passage must match in every window."""
    try:
        if len(profile) > 5500:
            raise ValueError()
        owner = unit(array("f", base64.b64decode(profile, validate=True)))
        clips, checks = [], []
        for rows, clip in voice_groups(report["segments"], samples(audio)):
            if len(clip) < 3*RATE:
                continue
            count = math.ceil(len(clip) / (20*RATE))
            if len(clips) + count > 20:
                for row in rows:
                    row["voice_check"] = "limit"
                continue
            checks.append((rows, len(clips), count))
            clips.extend(clip[i*len(clip)//count:(i+1)*len(clip)//count] for i in range(count))
        if not clips:
            report["notices"].append("Need at least three seconds of clear speech from one speaker.")
            return
        scores = [similarity(owner, v) for v in vectors(clips)]
        for group, (rows, start, count) in enumerate(checks, 1):
            possible = min(scores[start:start+count]) >= MATCH_THRESHOLD
            for row in rows:
                row["voice_check"] = "possible" if possible else "no_match"
                if len(rows) > 1:
                    row["voice_group"] = group
                if possible:
                    row["possible_owner"] = True
        report["notices"].append("Voice matches are estimates. Lines in one group share a comparison.")
    except (ValueError, RuntimeError, TypeError):
        for row in report["segments"]:
            row.pop("possible_owner", None)
            row["voice_check"] = "unavailable"
        report["notices"].append("Voice comparison unavailable. Review anonymous labels.")


if __name__ == "__main__":
    _worker()
