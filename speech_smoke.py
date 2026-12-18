"""Repeat the synthetic macOS speech comparison locally. Never reads personal audio."""
from array import array
import math
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import wave

import speech

CASES = [
    [("Rishi", "Rahul will finish the backend by Friday. Do not send the email.")],
    [("Lekha", "बुधवार को बैठक साढ़े तीन बजे नहीं, सवा चार बजे होगी।")],
    [("Lekha", "पहले बजट पचास हज़ार था। अब बजट पैंतीस हज़ार है।")],
    [("Lekha", "अभी मोबाइल एप्लिकेशन नहीं बनाना है। अगले दो हफ्ते बैकएंड पर फोकस करेंगे।")],
    [("Lekha", "कल सुबह नौ बजे गिटहब चेक करना। दो घंटे तक कोई रिमाइंडर मत देना।")],
    [("Lekha", "अभी मोबाइल ऐप नहीं बनाना है।"),
     ("Rishi", "We will focus entirely on the backend for the next two weeks.")],
]


def synthesize(parts):
    pcm = array("h")
    with TemporaryDirectory() as folder:
        for i, (voice, text) in enumerate(parts):
            path = Path(folder) / str(i)
            src, dst = str(path)+".aiff", str(path)+".wav"
            subprocess.run(["say", "-v", voice, "-o", src, text], check=True)
            subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", src, dst], check=True)
            pcm.extend(speech.samples(Path(dst).read_bytes()))
    return pcm


def noisy(pcm, seed):
    rng = random.Random(seed)
    sigma = math.sqrt(sum(x*x for x in pcm)/len(pcm))/3.1623
    return array("h", (max(-32768, min(32767, round(x+rng.gauss(0, sigma)))) for x in pcm))


def main():
    import io
    for i, parts in enumerate(CASES):
        pcm = synthesize(parts)
        print("Reference", *[text for _, text in parts])
        versions = {"clean": pcm}
        if len(parts) == 1:
            versions["10dB"] = noisy(pcm, i)
        for label, samples in versions.items():
            buf = io.BytesIO()
            with wave.open(buf, "wb") as out:
                out.setparams((1, 2, 16000, 0, "NONE", ""))
                out.writeframes(samples.tobytes())
            for model in speech.models():
                if model == "default":
                    continue
                report = speech.analyze(buf.getvalue(), model=model, retry=False)
                print(label, model, report["elapsed_ms"], *[s["text"] for s in report["segments"]], flush=True)


if __name__ == "__main__":
    main()
