# Speech pilot · Phase 1A

Open http://127.0.0.1:8000/ after starting `python3 serve_web.py`. In **Settings → Recording**, choose a language, optional local model and preview settings. Speech preferences persist in this browser outside private mode. Record with consent or import a clip of up to five minutes. There is no automatic owner enrollment.

- **Detect automatically** lets the primary model detect the language. For Whisper, **Mixed languages** cuts at low-energy points in 8–16 second windows and detects a language per window. A flagged window may be retried with the other installed model. A fixed language can help monolingual recordings. Short windows can split words and a language change inside one window can still be missed.
- **Live caption preview** processes the latest eight seconds about every three seconds through the local server. It skips ticks while busy, drops stale results on pause or stop and transcribes the entire recording again on stop. These previews are provisional and do not create notes or execute commands.
- **Estimate speakers** runs an optional local diarizer after capture. Anonymous labels refer only to this recording. A segment needs at least 75% coverage by one speaker and no more than 10% by others for a single label. Multi-speaker segments are often ambiguous. Estimates are for review only and cannot identify the owner or authorize actions.
- **Review temporary transcript** lets you play the audio, edit lines, remove unwanted content and proceed to notes. Review also opens for flagged local speech or speaker estimation. Local warnings use phrase repetition, possible script mismatches, malformed characters and low decoder scores. A clean result is not proof of accuracy. Discarding the review drops both transcript and audio. The note itself can contain verbatim excerpts.
- If Qwen is offline when the page loads, local Whisper still works and the browser extracts highlights. If Qwen fails during processing, retry or use highlights from the reviewed text. Browser-only deployments use Whisper Base and support language hints and transcript review. The local live preview, alternate models and speaker estimation are unavailable on Vercel.

## Checking a recording

Final Qwen3-ASR 1.7B requests default to verification unless explicitly disabled. For automatic language detection on clips up to 30 seconds without speaker labels (multiple lines or at least six seconds), Wingman checks the entire recording when a second Whisper model is available. Two consistent Whisper readings can propose wording for mixed-script assignments, missing questions or a name with matching nearby words. Open **Original Qwen transcript** in review to restore the first reading. A possible surname from only one reading remains uncertain. For other clips Wingman selects risky lines such as prices, names, corrections, dates and deadlines. It merges neighbouring selections with 750 ms of context and sends up to four clips to local Whisper Turbo within a 30-second total budget. A clip over 30 seconds is skipped. The review shows coverage and both readings. Generic numeric reminders can clear for matching amounts and clock formats with close timestamps and no quality conflicts. For an itemized rupee budget, a separate reading must agree with the labels, amounts, billing period and rejected price, the numeric sequence must match Turbo, and allocations must balance. A missing price found between matching sentences by two Whisper models stays flagged along with the preceding deadline. Heavy overlap can still erase words or merge events. Independent note warnings still apply. Silence, omitted words and names absent from the primary text may escape this check.

If a named English price statement ends in a short number without a unit, Wingman can check whether the speech was cut off. On recordings up to 45 seconds, a matching rupee quote in Turbo triggers one local Whisper Small pass within the shared verification deadline. Both readings must agree on the label and amount with overlapping timestamps. The resulting proposal retains a warning and the original reading. Use **Restore original amount** in transcript review to undo it. Two related models can share errors. Verify the amount before relying on it.

The notes endpoint uses direct extraction for supported clauses and Qwen3 4B for residual speech. It checks cited events, accepts explicit questions when enabled and highlights unresolved issues. Qwen2.5 1.5B checks generated notes and most rule-based notes. For rule-only notes with multiple named task owners, several linked schedules or an explicit schedule move, Qwen3 4B checks the relationships. A missing model (HTTP 404) falls back to Qwen2.5. The reviewer can add warnings and flag possible omissions. It cannot approve a flagged claim or add missing text. Install it with `ollama pull qwen2.5:1.5b`. If the review times out after nine seconds, returns malformed output or exceeds the input limit, check the status in the expanded note. Up to 40 items and 10,000 input characters are supported for this second review.

**Recording settings → Personal vocabulary → Learn from transcript edits** is on by default. Existing off settings are respected. The first eligible single-word spelling edit or correction joining two similar title-cased words into one name creates a local automatic replacement, visible with Undo in future transcript reviews. Discarded reviews do not count. Switching learning off pauses learned replacements and clears legacy pending pairs. Previously accepted, unambiguous pending spellings are imported when enabled. Private mode skips vocabulary. Manually added terms remain suggestions. Remove learned spellings in settings. No model training is involved.

Additional source checks look for missing explicit deadlines and recurring charges, and rejected times appearing on a schedule. The review count includes uncertain items across the checks. A zero model count does not guarantee the note is accurate. Explicit initial and approved rupee budgets with allocations are checked arithmetically. Recurring charges are separate. When amounts do not balance, verify whether any allocations are missing.

## Transcript regression benchmark

Run `python3 note_benchmark.py --self-check` to check the grader without running models. Run `python3 note_benchmark.py --verbose` with Ollama for the original 50 conversations. Run `python3 note_benchmark.py --holdout --verbose` for 12 additional bilingual cases. A nonzero exit means at least one conversation failed. Each required fact must match the appropriate fields of one unflagged item. An explicitly listed wrong alternative fails the case even in a flagged item. The scorer may penalize an old value quoted as historical context and can miss paraphrases. These are development cases used for tuning. Record model versions and rerun with new conversations before estimating real-world accuracy. Speech recognition is evaluated separately.

## Model discovery

Use a whisper.cpp build with `whisper-cli -ojf`. Set `WINGMAN_WHISPER_CLI` and `WINGMAN_WHISPER_MODEL` or use the default paths in [speech.py](../speech.py). Put multilingual `ggml-base.bin` and/or `ggml-small.bin` in `~/.cache/wingman/` for model selection. Model files are not committed. The language selector lists a subset of languages. Automatic detection uses the chosen model's vocabulary.

For experimental speaker estimates, set `WINGMAN_SPEAKER_DIR` to a directory containing `sherpa-onnx-*/bin/sherpa-onnx-offline-speaker-diarization`, `sherpa-onnx-pyannote-segmentation-3-0/model.onnx` and a compatible `embed.onnx`. The local pilot falls back to the existing `~/.cache/wingman/ami-test` directory. Review model licenses before redistribution.

## Repeatable checks

Use a mono 16-bit PCM WAV at 16 kHz. A reference must be a human transcript of the same clip. Omit it to measure runtime without scoring accuracy.

```sh
python3 speech_benchmark.py clip.wav --language auto --language mixed --reference reference.txt
python3 -m unittest discover
# With the local server, Chrome and the Playwright dependency from the README
NODE_PATH="$CHECK_DIR/node_modules" node tests/speech.cjs clip.wav
```

The benchmark prints aggregate metrics and retry notices without transcript text. It compares each distinct installed model. Mixed mode includes alternate-model retries, so its measurements describe a pipeline. Word scoring normalizes case and punctuation, preserves script, and uses whitespace boundaries. Use language-specific evaluation for text without spaces. Human checking is still needed for names, financial values and dates.

## Initial observations on this Mac

- A 35.7-second Hindi–English clip exposed script and repetition problems in single-pass decoding. Mixed mode identified both languages, retried one section and recovered several English details. The Hindi opening, some technical names and day of week still needed review. A local Base-first run took about 2.4 seconds, and a Small-first run took about 3.9 seconds. These are individual runs, not accuracy rankings.
- A multi-speaker AMI excerpt produced both single-speaker and uncertain labels. No speaker error rate has been established.
- A synthetic planning clip exposed a deadline split across Whisper segments. The final browser run with local Whisper and Qwen kept Thursday at 2pm, Friday at 4pm and the 90,000 rupee budget with 5% discount. A targeted check only extends a bare English weekday with a uniquely supported adjacent time. Broader date and unit validation remains open.
- Browser tests use an isolated Chrome profile and a WAV-backed microphone. They do not test real microphone hardware, ambient noise, owner identity or physical phones.

## Developer Testing Mode on localhost

Use Recording settings to enable this switch before a consented recording or audio import. The switch starts off and persists through reloads in the same tab session. Private mode turns it off. It does not capture Assistant dictation or the live caption stream. The hosted site and Cloudflare gateway have no test storage route.

Each test creates a timestamped folder under `~/.cache/wingman/developer-runs/` outside the repository and web root. Files are unencrypted. The folder holds original media, a 16 kHz WAV for reproducing the run, a report with raw and reviewed segments, settings, inference times, warnings, errors and the generated note, plus comparisons for the other installed speech models. When Turbo already rechecked selected passages, its partial reading and coverage are in the raw report instead of a second full-file comparison. The comparison runs in the background without speaker analysis and can be skipped if one is already running. Background comparisons never substitute another model. Use a fixed language when benchmarking a single model.

Closing transcript review or choosing Discard removes that test copy. Closing the tab or deleting a regular note does not delete test files. Delete all testing data in Recording settings clears all local test folders while keeping ordinary browser notes. The localhost server checks for files older than 24 hours on startup and every five minutes while running. If it is stopped, the files remain until it runs again.

## Hindi and English smoke test · 19 December 2026

Run `python3 speech_smoke.py` on macOS with the Lekha and Rishi voices. Five scripted clips have clean and seeded 10 dB noise versions. One extra clip switches voices and languages. The script compares installed models offline. The separate manual Sarvam Saaras v3 comparison used only these 11 synthetic inputs. There is no automatic cloud fallback.

- Whisper Base frequently switched scripts. Small omitted the English clause on the two-voice clip. Large v3 Turbo Q5_0 omitted the Hindi clause in auto mode and changed a noisy budget from 35,000 to 25,000.
- Qwen3-ASR 0.6B had difficulty with the English half of the synthetic switch. The 1.7B model initially dropped the first half. Splitting on sustained quiet gaps recovered both halves with 1.7B. After segmentation its median end-to-end local transcription time was 1.595 seconds for these short synthetic clips. It still mangled GitHub and a noisy two-week duration.
- Saaras v3 preserved the corrected budget and meeting time in both conditions and both clauses of the language switch. It misheard GitHub. These are qualitative observations on synthetic voices, not population accuracy estimates.

The recorder prefers local Qwen3-ASR 1.7B when installed, then 0.6B, then the configured Whisper default. Use Auto for Hinglish. Existing explicit selections take precedence. Preview captions still use Whisper. The optional MLX worker uses Python 3.12 and mlx-audio 0.6.12 under `~/.cache/wingman/asr/env`. Model directories under that same asr root are `big` for mlx-community/Qwen3-ASR-1.7B-4bit and `qwen` for mlx-community/Qwen3-ASR-0.6B-4bit. Each requires the complete snapshot and a `ready` marker after a successful offline load. Whisper Turbo uses `~/.cache/wingman/ggml-large-v3-turbo-q5_0.bin`.
