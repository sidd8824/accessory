"""Capture a single utterance with macOS on-device speech recognition."""

import math
import queue
import threading
import time
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from unicodedata import category


class MicrophoneError(RuntimeError):
    """The microphone or on-device speech recognition could not be used."""


_RUN_LOOP_STEP = 0.05
_PERMISSION_TIMEOUT = 30.0
_UTTERANCE_PAUSE = 1.2
_UTTERANCE_EXTENSION = 8.0
_MAX_CAPTURE = 55.0
_FINAL_RESULT_TIMEOUT = 0.75
_NO_SPEECH = ("kAFAssistantErrorDomain", 1110)
_SETTINGS = "System Settings > Privacy & Security"


@contextmanager
def _native_errors(message):
    try:
        yield
    except MicrophoneError:
        raise
    except Exception:
        raise MicrophoneError(message) from None


def _pump_run_loop(foundation, deadline):
    tick = min(deadline, time.monotonic() + _RUN_LOOP_STEP)
    remaining = tick - time.monotonic()
    if remaining > 0:
        foundation.NSRunLoop.currentRunLoop().runUntilDate_(
            foundation.NSDate.dateWithTimeIntervalSinceNow_(remaining)
        )
    # An empty run loop can return immediately.
    remaining = tick - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)


def _permission(foundation, name, key, status, *, authorized, undetermined, request):
    if status == authorized:
        return
    if status == undetermined:
        # TCC can terminate a process that requests access without a purpose string.
        if not foundation.NSBundle.mainBundle().objectForInfoDictionaryKey_(key):
            raise MicrophoneError(
                f"{name} permission needs {key} in the Python launcher's Info.plist."
            )
        granted = queue.SimpleQueue()
        request(granted.put)
        deadline = time.monotonic() + _PERMISSION_TIMEOUT
        while time.monotonic() < deadline:
            try:
                if granted.get_nowait():
                    return
                break
            except queue.Empty:
                _pump_run_loop(foundation, deadline)
        else:
            raise MicrophoneError(f"Timed out waiting for {name} permission.")
    raise MicrophoneError(f"Allow {name} access for your launcher in {_SETTINGS}.")


def _safe_snapshot(result):
    transcript = str(result.bestTranscription().formattedString() or "")
    return " ".join(
        "".join(
            char for char in transcript
            if char.isspace() or category(char) not in {"Cc", "Cs"}
        ).split()
    )


def listen(
    on_partial: Callable[[str], None] | None = None, *, wait_seconds: float = 3.0
) -> str:
    """Capture one utterance on the main thread and return its transcript or silence.

    The recognizer uses the system locale. Callbacks receive changed partial
    snapshots on the calling thread. The latest partial is used if finalization
    times out. The wait for speech is capped at 55 seconds.
    """
    if not math.isfinite(wait_seconds) or wait_seconds <= 0:
        raise ValueError("wait_seconds must be finite and positive")
    if threading.current_thread() is not threading.main_thread():
        raise MicrophoneError("macOS speech recognition must run on the main thread.")

    with _native_errors(
        "macOS microphone capture requires pyobjc-framework-AVFoundation and "
        "pyobjc-framework-Speech."
    ):
        import AVFoundation
        import Foundation
        import Speech

    recognizer_type = Speech.SFSpeechRecognizer
    mic = AVFoundation.AVCaptureDevice
    audio_type = AVFoundation.AVMediaTypeAudio
    with _native_errors("Could not check macOS speech or microphone permissions."):
        _permission(
            Foundation, "Speech Recognition", "NSSpeechRecognitionUsageDescription",
            recognizer_type.authorizationStatus(),
            authorized=Speech.SFSpeechRecognizerAuthorizationStatusAuthorized,
            undetermined=Speech.SFSpeechRecognizerAuthorizationStatusNotDetermined,
            request=lambda complete: recognizer_type.requestAuthorization_(
                lambda status: complete(
                    status == Speech.SFSpeechRecognizerAuthorizationStatusAuthorized
                )
            ),
        )
        _permission(
            Foundation, "Microphone", "NSMicrophoneUsageDescription",
            mic.authorizationStatusForMediaType_(audio_type),
            authorized=AVFoundation.AVAuthorizationStatusAuthorized,
            undetermined=AVFoundation.AVAuthorizationStatusNotDetermined,
            request=lambda complete: mic.requestAccessForMediaType_completionHandler_(
                audio_type, complete
            ),
        )

    with _native_errors("Could not configure on-device speech recognition."):
        recognizer = recognizer_type.alloc().init()
        if not recognizer or not recognizer.isAvailable():
            raise MicrophoneError("macOS Speech Recognition is unavailable.")
        supports_local = getattr(recognizer, "supportsOnDeviceRecognition", None)
        if supports_local is None or not supports_local():
            raise MicrophoneError(
                "On-device speech recognition is unavailable for the system language."
            )
        request = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
        request.setRequiresOnDeviceRecognition_(True)
        request.setShouldReportPartialResults_(True)

    updates = queue.SimpleQueue()
    received_audio = threading.Event()
    audio_failed = threading.Event()
    audio_lock = threading.Lock()
    audio_ended = False

    def handle_result(result, error):
        # Keep caller callbacks off native callback threads and out of queue locks.
        try:
            if error is not None:
                if (str(error.domain()), int(error.code())) == _NO_SPEECH:
                    updates.put(("", True, None))
                else:
                    updates.put((None, True, "On-device speech recognition failed."))
            elif result is not None:
                updates.put((_safe_snapshot(result), bool(result.isFinal()), None))
        except Exception:
            updates.put((None, True, "Could not read the speech recognition result."))

    def append_audio(buffer, _when):
        with audio_lock:
            if audio_ended or audio_failed.is_set():
                return
            try:
                request.appendAudioPCMBuffer_(buffer)
                received_audio.set()
            except Exception:
                audio_failed.set()

    def end_audio():
        nonlocal audio_ended
        with audio_lock:
            audio_ended = True
            request.endAudio()

    last_partial = ""
    last_change = None

    def read_updates():
        nonlocal last_partial, last_change
        if audio_failed.is_set():
            raise MicrophoneError("Could not send microphone audio to Speech Recognition.")
        while True:
            try:
                snapshot, final, error = updates.get_nowait()
            except queue.Empty:
                return None
            if error:
                raise MicrophoneError(error)
            if final:
                return snapshot
            if snapshot != last_partial:
                last_partial = snapshot
                last_change = time.monotonic()
                if on_partial is not None:
                    on_partial(snapshot)

    with ExitStack() as recognition:
        with ExitStack() as capture:
            with _native_errors("Could not start the macOS microphone."):
                engine = AVFoundation.AVAudioEngine.alloc().init()
                node = engine.inputNode()
                hardware_format = node.inputFormatForBus_(0)
                if not hardware_format.sampleRate() or not hardware_format.channelCount():
                    raise MicrophoneError("No active macOS microphone input was found.")
                task = recognizer.recognitionTaskWithRequest_resultHandler_(
                    request, handle_result
                )
                if task is None:
                    raise MicrophoneError("Could not start on-device speech recognition.")
                recognition.callback(task.cancel)
                capture.callback(end_audio)
                # Let the engine select the tap's format for the active input.
                node.installTapOnBus_bufferSize_format_block_(0, 2048, None, append_audio)
                capture.callback(node.removeTapOnBus_, 0)
                capture.callback(engine.stop)
                engine.prepare()
                started, _error = engine.startAndReturnError_(None)
                if not started:
                    raise MicrophoneError("Could not start the macOS microphone.")

            started_at = time.monotonic()
            speech_deadline = started_at + min(wait_seconds, _MAX_CAPTURE)
            capture_deadline = started_at + min(
                wait_seconds + _UTTERANCE_EXTENSION, _MAX_CAPTURE
            )
            while True:
                final = read_updates()
                if final is not None:
                    break
                deadline = speech_deadline
                if last_change is not None:
                    deadline = min(capture_deadline, last_change + _UTTERANCE_PAUSE)
                if time.monotonic() >= deadline:
                    break
                _pump_run_loop(Foundation, deadline)

        if not received_audio.is_set():
            raise MicrophoneError("The macOS microphone delivered no audio.")
        if final is not None:
            return final
        deadline = time.monotonic() + _FINAL_RESULT_TIMEOUT
        while True:
            final = read_updates()
            if final is not None:
                return final
            if time.monotonic() >= deadline:
                return last_partial
            _pump_run_loop(Foundation, deadline)
