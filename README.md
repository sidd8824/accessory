# Wingman

**A personal assistant that turns conversations into useful notes, brings back the right detail when you need it, and helps you follow through.**

Wingman starts as software on a laptop. The long-term goal is a phone app paired with a lightweight, open-ear accessory. The phone will manage memory, permissions and connected services. The accessory will let you request a private cue or speak to Wingman without reaching for a screen.

**Current stage** · Mac-backed recorder and read-only personal assistant, with simulations for external actions. See the [agent test guide and limitations](docs/agent-pilot.md). Our first priority is accurate notes from English, Hindi and mixed Hindi–English conversations.

[Try the web app](#browser-workspace) · [Run the offline pilot](#try-it-offline) · [Roadmap](#roadmap) · [Research](docs/research/README.md) · [Vercel setup](#vercel-preview)

## What a useful assistant should do

Imagine a teammate says, “The supplier quoted ₹52,000. Our approved budget is still ₹45,000. Hold the order and ask for a revised quote by Friday.”

- **During the meeting**, Wingman can look up the approved budget while the question is being asked. If you need help, a tap reveals a short cue and its source. If the conversation changes direction, the cue disappears.
- **After the meeting**, the note keeps the supplier quote separate from the approved budget. It records the hold, the follow-up and any unresolved questions. The new quote never silently replaces the budget.
- **When you ask for help**, Wingman can prepare a follow-up from the reviewed note. The planned assistant will confirm the recipient and draft before sending, then show whether delivery was verified.

The prototype lets you explore this workflow with sample data. It cannot send a real email or place an order.

## What works today

| Area | Available now | Still planned |
| --- | --- | --- |
| Recording and notes | Record or import audio, transcribe with local Qwen3-ASR or Whisper, auto-save editable notes, search and filter. Mac mode adds selective audio checks, structured extraction, a second local review and opt-in vocabulary suggestions. | Reliable code-switching, speaker attribution and stronger checks for names, amounts and deadlines. |
| Live co-pilot | The Python pilot searches SQLite during a turn and rechecks the complete question. The browser also checks rolling Mac captions against saved notes and offers expiring, tap-only cues. | Continuous multi-speaker input, measured cue timing and private earbud routing. |
| Memory | Local keyword retrieval, sources and date filters in Python. The browser demonstrates linked facts, revisions and conflict review. | One per-user vault with dated fact history, semantic search and synchronized corrections. |
| Assistant and activity | Scoped source retrieval, follow-ups, plain-text email import, draft download, Wikipedia lookup, simulated approvals and searchable activity. | Real account connections, verified actions, recovery after interruptions and device-backed approval. |
| Reminders | In-page alerts, snoozing, timed focus, named rules and reviewable suggestions from notes and repeated choices. Missed deadlines can lead to a draft. | Reliable background delivery and coordination across devices. |
| Voice and accessory | Spoken output, browser dictation and optional voice matching for transcript review with a saved profile on the local recorder. | Validated speaker recognition, device authentication, native phone controls and wearable hardware. |

## Planned workflow

One conversation can contain a question, a decision and a request. Wingman should handle each relevant part independently. Waiting for an answer or approval should never block note-taking.

```mermaid
flowchart TD
    A["Spoken conversation or direct request"] --> B["Transcribe speech or accept typed input"]
    B --> C["Prefetch local facts as words arrive"]
    B --> D["Track speaker, intent and corrections"]
    C --> E["Recheck the complete thought and drop stale matches"]
    D --> E
    E --> F["Start every relevant path independently"]
    F --> G["Live co-pilot"]
    F --> H["Notes and memory"]
    F --> I["Direct assistant"]
    G --> J["Check need, evidence and conflicts"]
    J --> K["Offer only reliable help"]
    K --> L["Tap before expiry and recheck source"]
    L --> M["Reveal a short sourced cue"]
    H --> N["Extract facts, decisions and open questions"]
    N --> O["Check details and flag uncertainty"]
    O --> P["Save topic summaries and dated facts"]
    I --> Q["Resolve context and select skills"]
    Q --> R["Check plan, gather evidence and critique result"]
    R --> S["Answer or prepare a draft"]
    S -->|Answer or draft only| U
    S -->|External change| Y{"Exact action approved?"}
    Y -->|Yes| T["Execute and verify outcome"]
    Y -->|No or expired| U
    T --> U["Log outcome or blocker in Activity"]
    AA["Timer or task event"] --> V
    P --> V["Review deadlines, feedback and opportunities"]
    U --> V
    V --> W["Suggest useful help or a preference change"]
    W -->|User accepts| X["Apply scoped rule or start a request"]
    P -.->|Future recall| C
    X -.->|New request| Q
    X -.->|Future context| D
```

[Detailed workflow and design decisions](docs/wingman-design.md) · [Mermaid source for Notion](docs/wingman-workflow.mmd)

### How Wingman should remember

| Memory | Example | Lifetime |
| --- | --- | --- |
| Working context | The words still being revised by speech recognition | Current turn |
| Session context | Which emails “those messages” refers to | Current discussion or authorized task |
| Episodic memory | A dated summary of yesterday’s meeting, decisions and unresolved questions | Configurable retention, with pinned summaries |
| Semantic memory | The approved budget and when it changed | Until corrected or deleted, with dated versions |
| Preferences | “Remind me only three hours before this deadline” | Until revoked, changed or expired |
| Activity history | Which draft was approved, what ran and whether it succeeded | Searchable under the user's retention settings |

The existing SQLite full-text search is the baseline. We’ll compare it with semantic retrieval on the same questions before choosing additional infrastructure. A newer note may describe an older event, so the planned vault will track when a fact was true separately from when it was saved.

### Privacy and control

- **Listen deliberately.** Start capture with consent and make stopping easy. New recordings produce notes without creating a permanent audio or full-transcript archive. Notes can contain verbatim excerpts.
- **Keep ambient assistance quiet.** Live general answers are opt-in. A cue waits for a tap. In direct conversation, spoken replies follow the user's settings. The proposed Balanced mode acknowledges longer tasks, gives occasional meaningful updates and announces verified outcomes. Users can choose quieter settings.
- **Explain blockers.** When speech is enabled, explain what is missing and how to continue. Keep the issue visible in Activity. Silence never grants permission.
- **Confirm consequential actions.** Approval applies to one exact action. Changing the recipient, content or destination requires renewed approval. A missed deadline may prompt an offer to draft an extension request. It never authorizes sending one.
- **Know where data lives today.** Browser storage is unencrypted and separate from the Python vault. Private mode makes new session content temporary. Existing notes and independent draft copies can remain visible. Use sample data on shared devices.

Advanced privacy review, encryption and key management are deferred to a separate design phase before customer deployment.

## Roadmap

1. **Get notes right.** Compare Whisper, Qwen3-ASR and Meta Omnilingual ASR on consented multilingual clips, including Hinglish. Run extraction on human transcripts too, so errors can be traced to the right stage.
2. **Build the shared memory backend.** Connect notes, facts, source revisions, scoped preferences and session references. Test corrections, deletion and conflicting evidence.
3. **Validate live assistance.** Compare mid-sentence prefetch against waiting for the full question. Measure how often a cue is correct, timely and actually useful.
4. **Connect tools gradually.** Begin with read-only email retrieval and sourced follow-ups. Add draft review, explicit approval, verified execution and recovery before broader automation.
5. **Bring Wingman to the phone and ear.** Test background reminders, audio routing and a physical button on real devices before committing to custom hardware.

See the [research findings and experiment plan](docs/research/README.md), [repository field guide](docs/research/catalog.md) and [memory comparison](docs/research/memory.md). These cover design options under evaluation.

## Browser workspace

```sh
python3 serve_web.py
```

Open [Wingman](http://127.0.0.1:8000/) in your browser. The flask icon opens **Try a workflow**. Start with **Review a planning session**. Expand the sample note, draft an email from selected points, then open Activity to inspect the timeline. No credentials are needed.

- **Assistant → Choose sources** starts a personal session on localhost or a paired Mac. Choose a note, eligible notes and Memory, or session files. Ask about a date or topic, inspect Sources and checks and draft a follow-up. The separate Wikipedia control sends only the approved title. Use Examples to test nine simulated connections, a failed lookup, a two-source comparison or a draft approval. The examples use patterns and fixtures. It cannot access real accounts, navigate a phone or take external actions.
- **Memory** searches notes and manages linked facts, people, preferences, sources and previous versions. The example library is temporary. Resolve a disputed budget to see how conflicting values pause recall.
- **Co-pilot** includes practice turns. Enable live captions in recording settings to test personal cues during a Mac recording. Watch a tentative match change, then tap to reveal a cue. General answers are optional and use examples.
- **Reminders** supports lead times, focus periods, snoozing and deadline recovery. Alerts need a visible, active page and may run late. An extension request opens a draft for review.
- **Settings** covers voice, recording, device previews, permissions, privacy, export and deletion. Voice identity and accessory pairing are simulated. Paired dictation uses Mac Whisper. Unpaired dictation and simulated spoken approvals may use a remote speech service. Approvals only affect simulations. Spoken output uses the current audio output.
- **Private mode** keeps new notes and assistant activity temporary. Existing saved data remains on the device and can still be visible. Preferences persist. Drafts created in ordinary mode retain their own copy of selected note text in Activity after a note is deleted.

For a repeatable browser check, start the local server and run the following in another terminal with Node.js and Chrome installed. This uses a temporary dependency directory and an isolated browser profile. Speech approval results are simulated.

```sh
CHECK_DIR=$(mktemp -d)
npm install --prefix "$CHECK_DIR" playwright-core
NODE_PATH="$CHECK_DIR/node_modules" node tests/frontend.cjs
```

Open [Record](http://127.0.0.1:8000) and allow the microphone, or import a browser-decodable audio clip (up to five minutes, 75 MB). Space starts and stops capture. The recorder stops at 4:55. Get permission from everyone first. Use recording settings to select a microphone or opt into a separate Questions section.

[Notes](http://127.0.0.1:8000/#notes) opens after processing and saves automatically. Search, filter, expand, edit or delete individual items. Browser storage is unencrypted, scoped to the browser profile and site origin, and separate from the CLI vault. Clearing site data removes it. New entries have no audio or transcript archive. Notes can include verbatim excerpts, particularly for short recordings. Older entries keep their original audio and transcript until the note is deleted. Failed processing keeps audio in the tab for Retry or Discard.

[Speech pilot and benchmarks](docs/speech-pilot.md) covers mixed-language input, provisional live captions, optional speaker estimates and temporary transcript review.

**Local Mac mode** uses whisper.cpp when installed. If Ollama is unavailable, local transcription still works with browser-extracted highlights. The default binary and model are read from `~/.cache/wingman`. Override with `WINGMAN_WHISPER_CLI` and `WINGMAN_WHISPER_MODEL`. Start [Ollama](https://ollama.com/download/mac), run `ollama pull qwen3:4b` and reload. For the second review, also run `ollama pull qwen2.5:1.5b`. Check the active model in Recording settings. These notes can include decisions, action items, schedules, questions and suggested corrections. Confirm details before relying on them. No calendar actions run.

**Browser mode** runs on the hosted site or when the local speech engine is unavailable. It downloads Transformers.js from jsDelivr and multilingual Whisper Base weights from Hugging Face on first use. The browser needs network access for these assets and enough RAM for WebAssembly inference. The recorder processes audio on the device. Simple rules select up to twelve short excerpts and flag likely actions, decisions, commands, dates and optional questions. Expect omissions, especially with mixed languages, names and poor punctuation. This mode does not run Qwen. The setting controls the Questions section, not redaction of spoken questions.

**Optional local overlap check** runs only on short, verified Qwen 1.7B recordings with automatic language detection and speaker labels off. When both Whisper readings restore a missing price beside a suspicious deadline, Wingman tries to separate two voices and check for an omitted English question. A candidate appears at the end of review with its original timestamp. The Questions setting controls inclusion in notes. Check the audio for the answer and date. The separated tracks are temporary and the check shares the existing verification timeout.

To install the optional worker on an Apple Silicon Mac with Python 3.12, run these commands once. The worker loads the downloaded weights offline.

```sh
root="$HOME/.cache/wingman/separation"
python3.12 -m venv "$root/env"
"$root/env/bin/pip" install --only-binary=:all: torch==2.8.0 torchaudio==2.8.0 numpy
curl -fL https://download.pytorch.org/torchaudio/models/conv_tasnet_base_libri2mix.pt -o "$root/conv_tasnet_base_libri2mix.pt"
```

If you are using the CLI installed in the Wingman cache, start it in a separate Terminal window:

```sh
OLLAMA_HOST=127.0.0.1:11434 ~/.cache/wingman/ollama/ollama serve
```

In another window, run `~/.cache/wingman/ollama/ollama pull qwen3:4b` if the model has not been downloaded, then run `python3 serve_web.py` from this repo.

The earlier conversation demo is available at [localhost:8000/workspace/](http://127.0.0.1:8000/workspace/). Pick **Budget agreement** and click **Run turn** to see the memory match, its measured lookup time, and Wingman's correction decision. Click **Hear answer** to open the result. Switch to **Ask Wingman**, check the selected source, and enter “Draft a follow-up email to Rahul.” The **Web lookup** example uses a fixture by default. Switch the setting to **Wikipedia · live** for a real lookup.

The browser demo evaluates one submitted turn at a time and shows what the lookup found. Use the native Mac pilot to test recognition and retrieval as speech arrives. Browser microphone input is available on localhost in supported browsers and may use an online speech service.

### Vercel preview

Deploy from the repository root so the static `web/` folder and the Python `api/evaluate.py` function ship together:

```sh
npx vercel login
npx vercel
```

For Git deployment, import the repository into Vercel with the repository root as Root Directory and use the checked-in `vercel.json` settings (Other framework, static output `web`, no frontend build). No keys are required. Open the assigned HTTPS domain to use Record and Notes. Test a short public clip first. A preview domain, production domain and localhost each have separate notes. The Mac server is not exposed.

On Vercel, open `/workspace/` for the separate conversation demo. The deployed workspace uses built-in sample notes. Its API rejects custom notes, and it sends typed turns to the server for evaluation. Use fictional or public text. The localhost server supports custom notes saved in that browser, and the Mac pilot keeps its own vault on the device. No API credentials are needed for sample answers or Wikipedia lookup.

## Try it offline

Requires Python 3.10 or later with SQLite FTS5. The keyboard demo needs no packages, credentials, or microphone.

```sh
python3 wingman.py --demo --quiet --trace-gate
```

1. Enter `Good morning, what was the studio budget?`. Wingman signals that an answer is ready. Enter `/reply I think it was 60,000 with 5% off`, then press Enter on an empty line. The correction comes from the note, which says ₹90,000 and 5% off.
2. Repeat the question and enter `/reply 90,000` before tapping. The answer is withdrawn. In microphone mode the reply is evaluated before offering the answer.
3. Ask the budget question again and press Enter on an empty line to open the offer. Then enter `/ask Draft a follow-up email to Rahul`. Wingman displays a draft from the note you opened. You can also select a note explicitly with `/use ID`.
4. Enter `What is SQLite?`, wait for the cue, then press Enter. The demo plays back a short answer from an offline fixture and displays its source. For a memory-plus-web demo, enter `/use 5`, then ask `What is the current pricing for that model?`. The displayed pricing is fictional.
5. Enter `/quit` when done. The demo database is temporary.

Remove `--quiet` on macOS to hear playback. Add `--tone` to request a terminal bell with the cue. Its behavior depends on your terminal settings. Wingman uses your Mac's current audio output, so select your earbuds in Sound settings before using spoken answers.

## Use the Mac microphone

Use a Python framework build from [python.org](https://www.python.org/downloads/macos/).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyobjc-framework-AVFoundation pyobjc-framework-Speech
.venv/bin/python launch_mic.py --demo --trace-gate
```

The launcher creates and signs a local copy of the Python app with the required microphone and Speech Recognition permission messages. Grant Wingman Mic or your terminal permission if macOS prompts. Check **System Settings → Privacy & Security → Microphone** and **Speech Recognition** if capture is unavailable. The system's speech language must support on-device recognition.

Enter `/listen` to capture the other person's question. Wingman then asks you to reply aloud or wait. Press Enter after the cue for a short answer. Enter `/speak` to address Wingman directly. Each capture is started explicitly. The pilot uses separate recording windows for the two speakers.

## Save notes and use web lookup

```sh
python3 wingman.py
python3 wingman.py --web
python3 wingman.py --web --live-web
```

The first command uses personal notes on disk. The second also enables no-key Wikipedia lookup for direct questions such as `/ask What is SQLite?`. The third allows lookups for supported public topics during conversational turns. Replace `wingman.py` with `launch_mic.py` to add the microphone controls. Web answers show source links after a tap. If a sourced answer is too long for a short nudge, use `/read` after opening it to hear the full answer.

For current information such as model pricing, set `TAVILY_API_KEY` in your local shell environment and run:

```sh
python3 wingman.py --web --web-provider tavily
```

Add `--live-web` to allow supported public questions during a conversation. Mark a public model ID when adding a note to allow follow-ups such as “What is the current pricing for that model?” Use `/ask Search the web for <public query>` to submit a query explicitly. Conversational lookups send only recognized public topic names or supported public model IDs. Explicit searches send the query you supply. The Tavily adapter returns the provider's summary and source links. Check those links for consequential or time-sensitive information.

Use `/add` to save a note and optional source, `/notes` to list them, `/use ID` to choose one for a follow-up, and `/delete ID` to remove it. Enter `/use` by itself to switch back to the current conversational context. The default Mac database is `~/Library/Application Support/Wingman/notes.db`. Use `--db PATH` to open a particular database, including a vault from the legacy CLI. Back up the database if you need to keep copies of your notes. The pilot keeps live audio and temporary transcripts out of persistent storage.

## Verify and measure

```sh
python3 -m unittest discover -v
python3 test_simulation.py
```

The tests use fixtures and mocked audio or network interfaces. The simulator reports local retrieval latency and simulated lead time before the last word. Microphone recognition, reply timing, and the start of audible playback need separate measurements on the target Mac and earbuds.

Live coaching uses English rules for supported facts such as amounts, discounts, dates, times, and named choices. Web lookup, email drafts, and tap-to-hear are available in the pilot. The email tool creates a reviewable draft. Sending messages, placing orders, and model fine-tuning are future work.

## Pilot evaluation

Start with opt-in pairs and test three separate scenarios: recall while speaking, a public lookup on request, and a follow-up draft from a reviewed note. Run one end-to-end session that connects all three. Compare the recall trial with a single lookup after the question ends. Record whether the cue arrived before the conversation moved on, whether the fact and source were right, and whether the participant would use it again. Record cue errors and missed cues alongside timing. The browser lookup timings measure search work only. Use the Mac and target earbuds to measure time from the end of a question to audible output.

Include conflicting and outdated notes, unavailable dates, and incorrect units in the trial. Wingman stays quiet for conflicting top matches, and relative date filters operate on the saved note date. Keep web lookup optional and the action path draft-only while evaluating whether the cue and the draft each save time.

### Pair the deployed recorder with a Mac

With local speech models installed, Ollama running and the official cloudflared
executable at `~/.cache/wingman/tunnel/cloudflared`, run `python3 mac_tunnel.py`.
Open https://accessory-five.vercel.app in Chrome and choose Settings → Mac backend.

- On this Mac paste the contents of `~/.cache/wingman/tunnel/direct.txt` and allow local network access.
- On a different device use `~/.cache/wingman/tunnel/pair.txt` only when available.
  Audio and transcripts then travel through Cloudflare. Quick Tunnel DNS and availability vary.
- Treat both codes like passwords. They grant access to speech, note generation and the read-only agent API.
  Disconnect in Settings to forget the code in this tab. Stop the launcher with
  Ctrl+C to revoke access. Restarting generates new codes.
- Keep the Mac awake. The browser stores notes locally. Pairing does not sync
  notes or enable the simulated integrations.
