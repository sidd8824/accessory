"""Opt-in, loopback-only speech diagnostics. No HTTP read endpoint."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import threading
import time
from uuid import uuid4

from speech import analyze, models

ROOT = Path.home() / ".cache/wingman/developer-runs"
LOCK = threading.Lock()
SLOT = threading.BoundedSemaphore(1)
RUN = re.compile(r"\d{10}-[0-9a-f]{32}")
DAY = 86400


def purge(all_runs=False):
    with LOCK:
        if ROOT.exists():
            for folder in ROOT.iterdir():
                if RUN.fullmatch(folder.name) and (all_runs or int(folder.name[:10]) <= time.time() - DAY):
                    shutil.rmtree(folder)


def janitor():
    while True:
        try:
            purge()
        except OSError:
            pass
        time.sleep(300)


def write(folder, name, data):
    with LOCK:
        if not folder.is_dir():
            return False  # Deleted during inference. Never recreate a run.
        tmp = folder / (name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(folder / name)
        return True


def compare(folder, audio, primary, language, verified=""):
    try:
        installed = models()
        for key, path in installed.items():
            if key in ("default", verified) or path == installed.get(primary):
                continue
            try:
                result = analyze(audio, model=key, language=language, retry=False)
            except Exception as exc:
                result = {"error": str(exc)[:400]}
            if not write(folder, "comparison-" + key + ".json", result):
                return
    finally:
        SLOT.release()


def handle(handler):
    port = handler.server.server_port
    host = handler.headers.get("Host")
    if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
            or handler.headers.get("Origin") != "http://" + host
            or handler.headers.get("X-Wingman-Test") != "1"):
        return handler.send_json(403, {"error": "Local recording window required."})
    try:
        payload = receive(handler)
        return handler.send_json(200, payload)
    except (ValueError, RecursionError):
        return handler.send_json(400, {"error": "Invalid test data or run no longer available."})
    except OSError:
        return handler.send_json(500, {"error": "Check available disk space and folder permissions."})


def receive(handler):
    headers = handler.headers
    action = headers.get("X-Test-Action")
    if action == "clear":
        purge(True)
        return {"deleted": True}
    length = int(headers.get("Content-Length", "0"))
    if action == "start":
        if not 0 < length <= 75 * 1024 * 1024:
            raise ValueError
        audio = handler.rfile.read(length)
        if len(audio) != length:
            raise ValueError
        suffix = {"audio/wav": "wav", "audio/webm": "webm", "audio/mp4": "m4a",
                  "audio/mpeg": "mp3", "audio/ogg": "ogg"}.get(headers.get_content_type(), "bin")
        folder = ROOT / (str(int(time.time())) + "-" + uuid4().hex)
        with LOCK:
            folder.mkdir(parents=True, mode=0o700)
            try:
                (folder / ("original." + suffix)).write_bytes(audio)
            except OSError:
                shutil.rmtree(folder)
                raise
        return {"id": folder.name}
    key = headers.get("X-Test-Run", "")
    if not RUN.fullmatch(key):
        raise ValueError
    folder = ROOT / key
    if action == "discard":
        with LOCK:
            if folder.is_dir():
                shutil.rmtree(folder)
        return {"deleted": True}
    if not folder.is_dir():
        raise ValueError
    if action == "compare":
        if not 0 < length <= 9604096:
            raise ValueError
        audio = handler.rfile.read(length)
        with LOCK:
            if not folder.is_dir():
                raise ValueError
            (folder / "input.wav").write_bytes(audio)
        if not SLOT.acquire(False):
            return {"skipped": "Another comparison is running."}
        threading.Thread(target=compare, args=(folder, audio, headers.get("X-Model"),
                        headers.get("X-Language"), headers.get("X-Verified")), daemon=True).start()
        return {"started": True}
    if action != "report" or not 0 < length <= 2000000:
        raise ValueError
    data = json.loads(handler.rfile.read(length))
    if not isinstance(data, dict):
        raise ValueError
    data["updated"] = datetime.now(timezone.utc).isoformat()
    if not write(folder, "report.json", data):
        raise ValueError
    return {"saved": True}
