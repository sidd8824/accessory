import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pilot_audio


def _objc_class(instance, **methods):
    return SimpleNamespace(alloc=lambda: SimpleNamespace(init=lambda: instance), **methods)


def _result(text, *, final=False):
    return SimpleNamespace(
        bestTranscription=lambda: SimpleNamespace(formattedString=lambda: text),
        isFinal=lambda: final,
    )


def _error(code, domain="kAFAssistantErrorDomain"):
    return SimpleNamespace(domain=lambda: domain, code=lambda: code)


class TestPilotAudio(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.events = []
        self.send_audio = True
        self.tapped = False
        self.results = []
        self.final_on_end = None
        self.task = Mock(cancel=lambda: self.events.append("cancel"))
        self.request = Mock(endAudio=self._end_audio)
        self.recognizer = Mock(
            isAvailable=lambda: True,
            supportsOnDeviceRecognition=Mock(return_value=True),
            recognitionTaskWithRequest_resultHandler_=self._start_task,
        )
        self.speech_auth = Mock(return_value=3)
        self.speech_prompt = Mock()
        self.mic_auth = Mock(return_value=3)
        self.mic_prompt = Mock()
        self.bundle = Mock()
        speech = SimpleNamespace(
            SFSpeechRecognizer=_objc_class(
                self.recognizer,
                authorizationStatus=self.speech_auth,
                requestAuthorization_=self.speech_prompt,
            ),
            SFSpeechRecognizerAuthorizationStatusAuthorized=3,
            SFSpeechRecognizerAuthorizationStatusNotDetermined=0,
            SFSpeechAudioBufferRecognitionRequest=_objc_class(self.request),
        )
        node = SimpleNamespace(
            inputFormatForBus_=lambda _bus: SimpleNamespace(
                sampleRate=lambda: 48000, channelCount=lambda: 1
            ),
            installTapOnBus_bufferSize_format_block_=self._install_tap,
            removeTapOnBus_=lambda _bus: self.events.append("remove"),
        )
        self.engine = Mock(
            inputNode=lambda: node,
            startAndReturnError_=Mock(return_value=(True, None)),
            stop=lambda: self.events.append("stop"),
        )
        av = SimpleNamespace(
            AVCaptureDevice=SimpleNamespace(
                authorizationStatusForMediaType_=self.mic_auth,
                requestAccessForMediaType_completionHandler_=self.mic_prompt,
            ),
            AVMediaTypeAudio="audio",
            AVAuthorizationStatusAuthorized=3,
            AVAuthorizationStatusNotDetermined=0,
            AVAudioEngine=_objc_class(self.engine),
        )
        foundation = SimpleNamespace(
            NSBundle=SimpleNamespace(mainBundle=lambda: self.bundle),
            NSRunLoop=SimpleNamespace(currentRunLoop=lambda: self),
            NSDate=SimpleNamespace(dateWithTimeIntervalSinceNow_=lambda delta: self.now + delta),
        )
        self.enterContext(patch.dict(
            sys.modules, {"AVFoundation": av, "Foundation": foundation, "Speech": speech}
        ))
        self.enterContext(patch.object(
            pilot_audio, "time", SimpleNamespace(monotonic=lambda: self.now, sleep=self._sleep)
        ))

    def _install_tap(self, bus, size, fmt, callback):
        self.tapped = True
        if self.send_audio:
            callback(object(), None)

    def _end_audio(self):
        self.events.append("end")
        if self.final_on_end is not None:
            self.handle_result(_result(self.final_on_end, final=True), None)

    def _start_task(self, request, handler):
        self.handle_result = handler
        return self.task

    def _sleep(self, seconds):
        self.now += seconds

    def runUntilDate_(self, date):
        self.now = date
        if self.tapped and self.results:
            self.handle_result(*self.results.pop(0))

    def test_delivers_full_revised_snapshots_before_returning_final(self):
        self.results = [
            (_result("go left"), None),
            (_result("go west"), None),
            (_result("go west"), None),
        ]
        self.final_on_end = "Go west.\x1b"
        snapshots = []

        def on_partial(snapshot):
            self.assertIs(threading.current_thread(), threading.main_thread())
            snapshots.append(snapshot)

        self.assertEqual(pilot_audio.listen(on_partial), "Go west.")
        self.request.setRequiresOnDeviceRecognition_.assert_called_once_with(True)
        self.assertEqual(snapshots, ["go left", "go west"])
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])
        self.assertLess(self.now, 3.0)

    def test_native_no_speech_is_silence(self):
        self.results = [(None, _error(1110))]
        self.assertEqual(pilot_audio.listen(), "")

    def test_timed_out_recognition_with_audio_and_no_text_is_silence(self):
        self.assertEqual(pilot_audio.listen(wait_seconds=0.1), "")
        self.assertLess(self.now, 0.9)

    def test_timed_out_recognition_returns_last_partial(self):
        self.results = [(_result("hello"), None)]
        self.assertEqual(pilot_audio.listen(wait_seconds=0.1), "hello")
        self.assertLess(self.now, 2.1)
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])

    def test_capture_with_no_buffers_raises(self):
        self.send_audio = False
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "delivered no audio"):
            pilot_audio.listen(wait_seconds=0.1)
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])

    def test_recognition_failure_cancels_capture(self):
        self.results = [(_result("hello"), None), (None, _error(1101))]
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "recognition failed"):
            pilot_audio.listen()
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])

    def test_start_failure_cleans_up_installed_tap(self):
        self.engine.startAndReturnError_.return_value = (False, "arbitrary native details")
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "start the macOS microphone"):
            pilot_audio.listen()
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])

    def test_unsupported_on_device_recognition_does_not_start_a_task(self):
        self.recognizer.supportsOnDeviceRecognition.return_value = False
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "On-device.*unavailable"):
            pilot_audio.listen()
        self.assertFalse(self.tapped)

    def test_first_use_without_usage_description_avoids_native_prompt(self):
        self.speech_auth.return_value = 0
        self.bundle.objectForInfoDictionaryKey_.return_value = None
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "NSSpeechRecognitionUsageDescription"):
            pilot_audio.listen()
        self.speech_prompt.assert_not_called()

    def test_authorization_prompts_accept_grants_and_reject_denials(self):
        self.speech_auth.return_value = self.mic_auth.return_value = 0
        self.speech_prompt.side_effect = lambda reply: reply(3)
        self.mic_prompt.side_effect = lambda _media_type, reply: reply(False)
        with self.assertRaisesRegex(pilot_audio.MicrophoneError, "Allow Microphone"):
            pilot_audio.listen()
        self.speech_prompt.assert_called_once()
        self.mic_prompt.assert_called_once()
        self.assertFalse(self.tapped)

    def test_caller_interruption_stops_and_cancels(self):
        self.results = [(_result("hello"), None)]
        with self.assertRaises(KeyboardInterrupt):
            pilot_audio.listen(Mock(side_effect=KeyboardInterrupt))
        self.assertEqual(self.events, ["stop", "remove", "end", "cancel"])


if __name__ == "__main__":
    unittest.main()
