# Wingman research and design decisions

14 December 2026 · Working proposal for discussion · No app or backend changes

**Start with the quality of one saved decision.** If Wingman turns a tentative quote into an approved budget, every later feature can spread that mistake. The most useful design change is to keep what was said, what was decided, what requires permission, and what actually happened distinguishable throughout the product. This does not require keeping the original audio or full conversation.

[Repository field guide](catalog.md) covers 135 distinct repositories with a takeaway and evidence link for each. [Memory deep dive](memory.md) examines 12 overlapping and additional projects with pinned links. These are source and documentation reviews. I did not run model benchmarks, test real speaker authentication, connect accounts or trial hardware. The selection favors projects relevant to the current prototype, documented interfaces and known limitations. It is not an exhaustive search of GitHub.

## The example that should drive the design

> Deepraj said the supplier quoted ₹52,000. Our approved limit is still ₹45,000. Don't order yet. Can you ask him for a revised quote by Friday?

| Surface | Expected behavior |
|---|---|
| Live cue | While “supplier quoted” is still arriving, look up the project locally. Do not classify ₹52,000 as a budget correction. A cue about the approved limit requires useful evidence and a tap. |
| Notes | Save the quote, approved limit, hold instruction and open question separately. Attribute the quote as reported speech. If speaker identity is uncertain, leave it unknown. |
| Memory | The supplier price and authorized budget are different fields. They coexist. The ₹7,000 difference is a derived calculation with both sources. |
| Assistant | In a meeting, the question may be directed at someone else. Record a proposed follow-up. In a direct request to Wingman, draft for the resolved contact and ask whether Friday is the reply deadline or the send date. |
| Approval | Read the exact recipient and intention when spoken interaction is permitted. Changing the recipient or text cancels prior approval. Silence leaves the draft pending. |
| Activity | Show the request, source revisions, draft, approval, provider receipt or unresolved delivery status. Search “emails sent this week” excludes drafts. |
| Reminder | A missed response can trigger an offer to follow up. A missed deadline cannot establish a reason for delay or authorize a message. |

## What to reuse and what to keep in Wingman

### 1. Capture and timing

[Omi](https://github.com/BasedHardware/omi/blob/main/backend/models/conversation.py#L216) separates structured meeting data into items. [Screenpipe](https://github.com/screenpipe/screenpipe#privacy-and-security) illustrates how many separate data destinations can exist even in a local-first system. Keep access decisions separate for microphone capture, local inference, cloud processing, personal search, sharing and voice playback. Display active capture and provide immediate stop. No passive screen archive.

[Whisper Streaming](https://github.com/ufal/whisper_streaming/blob/main/whisper_online.py#L396) commits the matching prefix of successive hypotheses. [Pipecat](https://github.com/pipecat-ai/pipecat/blob/main/src/pipecat/frames/frames.py#L642) distinguishes interim and final text. [LiveKit](https://github.com/livekit/agents/blob/main/livekit-agents/livekit/agents/voice/agent_session.py#L361) exposes preemptive generation. Borrow these ideas independently. Wingman already [rechecks complete turns](../../speculative_engine.py#L95). Add a turn ID, transcript revision and source revision to each candidate. Discard late results if any changed. A stable phrase can still be negated later. Prefetch local evidence freely within permissions. Public search waits for approved intent and a minimized query.

The end of sound, end of a thought and permission to speak are separate events. Ambient help remains tap-only. In a user-started conversation, answer direct turns until the user stops or the session expires. Keep progress silent unless asked. An unresolved blocker can be explained once and repeated once if enabled, then remain visible. Never play private speech through the laptop speaker just because an earbud disconnected.

### 2. Speech, Hinglish and speakers

Keep [browser Whisper](../../web/whisper-worker.js) for frictionless testing and [local Whisper](../../recording.py#L57) as a control. [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR/blob/main/README.md#L82) lists Hindi and English plus offline and streaming modes. Test 0.6B first on a supported runtime, then 1.7B only if needed. Verify hardware support, latency and memory before selecting either. Qwen3-ASR is a speech recognizer. The current Qwen3 4B note generator is a different job. Replacing both at once makes the cause of an error hard to diagnose.

[IndicLID](https://github.com/AI4Bharat/IndicLID) and [IndicXlit](https://github.com/AI4Bharat/IndicXlit) suggest searchable aliases across scripts. Keep the reviewed name or term intact. “Kal” can refer to yesterday or tomorrow. Use tense and recording date and ask when a consequential deadline remains ambiguous.

[pyannote](https://github.com/pyannote/pyannote-audio/blob/main/src/pyannote/audio/pipelines/speaker_diarization.py#L72) can provide exclusive speaker segments for alignment. [WhisperX](https://github.com/m-bain/whisperX/blob/main/README.md#L250) flags overlap limitations. [SpeechBrain](https://github.com/speechbrain/speechbrain/blob/develop/speechbrain/inference/speaker.py#L61) returns a similarity score and a threshold decision. Keep four separate questions. Is someone speaking? Who spoke when? Is this likely the enrolled owner? Was Wingman being addressed? Pitch is not distance. Volume varies with device gain and room acoustics. Do not save bystander voiceprints automatically. Use session labels unless a participant explicitly opts into durable identification. A name on one note need not become a biometric profile.

### 3. Notes and provenance without archiving conversations

[Current local extraction](../../recording.py#L180) checks that cited line IDs exist and original correction text occurs. That still permits a real line ID attached to the wrong amount. Apply schema validation, then check individual claims against the relevant event, units, polarity, speaker and modality. For “might move to Friday” save a proposal, not a scheduled event. Keep ambiguous names and amounts visibly unresolved. Never silently replace them with a plausible guess.

The browser currently uses rule-selected excerpts, so label them as highlights. Offer editable note blocks for decisions, tasks, deadlines, questions, answers, corrections and proposed commands. A searchable question can stay open. A later researched answer gets its own source and date. Record only minimal approved note content, note ID, time, speaker label if known, derivation and review status. Delete temporary audio and transcript buffers after processing or discard. A timestamp can locate a point in the session but cannot replay deleted audio. Explain this tradeoff. Corrections to notes must invalidate dependent cues and unapproved drafts.

### 4. Memory, learning and follow-up questions

Use four stores with different lifetimes. Temporary turn state holds unstable text. Session state holds references such as a selected email set. The durable vault holds reviewed notes, dated facts and preference rules. Activity records action outcomes. Keep the current lexical search as the control. Test local vectors plus reciprocal rank fusion for paraphrases. A [Graphiti search recipe](https://github.com/getzep/graphiti/blob/main/graphiti_core/search/search_config_recipes.py#L28) demonstrates rank fusion. A graph database is optional. See the [detailed memory comparison](memory.md) for how to test this.

For “show my emails to Deepraj last week” resolve sender, recipient, account, time zone and range. Keep message IDs and versions in the current session. “What did I promise?” searches within that set. “Was it delivered?” requires fresh evidence from the provider. RAG retrieves evidence, while session state resolves “it” and “those emails.” Recheck access on every follow-up. A disconnected account invalidates its references.

For reminders, give a one-off exception precedence over a default. A global two-hour mute delays delivery without shifting the underlying deadline. On expiry, send one useful catch-up instead of every missed notification. Repeated behavior may suggest a new default. Save it only with confirmation. Show scope, start, expiry and undo. A speaker quoting someone else's rule cannot modify the owner's preferences.

### 5. Actions, recovery and permissions

Prefer the provider API for stable IDs, narrow permissions and confirmation of results. MCP is an interface for offering tools. Wingman still decides whether an operation is allowed. Use browser accessibility information for supported gaps, and [AndroidWorld](https://github.com/google-research/android_world) to test a phone action in an emulator. A vision model may suggest where to tap. It cannot grant OS privileges. Keep the accessory button and audio route separate from phone automation.

[LangGraph interrupts](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/types.py#L977) can restart the interrupted node. [Temporal retry policy](https://github.com/temporalio/sdk-python/blob/main/temporalio/common.py#L53) permits an unlimited attempt count by default. A careless retry can send the same email twice. Use a durable operation ID, a checkpoint before the effect, an explicit attempt bound and provider reconciliation. If the provider may have accepted a send before timeout, mark delivery unknown. Check sent items or a provider receipt before offering a retry.

Approve exactly one account, action, recipient, body and attachment set for a short period. Treat spoken yes as meaningful only for a pending prompt and a deliberate interaction. Refuse unknown speakers and stale responses. For sensitive actions require stronger device confirmation such as a passkey. A web page, email or document may supply evidence but cannot authorize an action. Never put access tokens, raw transcripts or voice samples into diagnostic traces.

### 6. Reminders, deployment and device ownership

The [current planner](../../web/planner.js#L249) depends on an active page. A Vercel URL alone cannot provide always-on reminders. For the eventual app keep a local schedule, use [native notification IDs](https://github.com/expo/expo/blob/main/packages/expo-notifications/src/scheduleNotificationAsync.ts#L78), reconcile after reboot and time-zone changes, and designate one active delivery device. Store an absolute instant plus original zone and recurrence intent. Test turning off permission, crossing midnight and moving between laptop and phone.

Use Vercel for frontend experiments with synthetic data. Browser storage is scoped by origin and unencrypted. Consider IndexedDB transactions for prototype consistency, OS-protected key storage and encrypted SQLite for a native vault. Cloud sync requires an account boundary, conflict handling, revocation and recovery. Encryption at rest cannot protect records after the app has decrypted them. Keep prior versions only for a stated period. Deletion should remove indexes, derived references, stale caches and inappropriate history copies. Explain what independent artifacts survive, including already sent mail.

## Experiments to run before choosing dependencies

These are proposed comparisons. No accuracy figures or winners are claimed.

| Test | Comparison and evidence to collect | Decision rule |
|---|---|---|
| Hinglish speech | Start with 36 consented clips across three language mixes, two acoustic settings, two speaker configurations and three takes per cell. Include names, amounts, negation and corrected dates. Run identical files on browser Whisper, whisper.cpp and Qwen3-ASR. | Score exact critical fields, word and character errors, first stable text, final delay, memory and battery. Preserve script variants in scoring. Hold out speakers for confirmation. |
| Where a wrong note originates | Run one note extractor on human reference text and each recognizer output. Compare the browser rules separately. | If clean text still yields a wrong decision, fix extraction first. If clean text succeeds, inspect recognition or segmentation. |
| Speaker identity | Compare diarization alone with optional owner matching, including overlap, TV audio, another person saying yes and disconnected earbuds. | Report speaker swaps, unknown rejection, false acceptance and missed owner turns. Any erroneous authorization blocks real actions. A small clean trial cannot establish biometric security. |
| Live timing | Replay the same turns with final-only lookup, every partial and stable-prefix lookup. Include mid-sentence corrections and distractions. | Measure question-end to cue, tap to audio, stale offers, false interruptions, wasted lookups and useful answers before topic change. Keep prefetch only if it improves useful timing. |
| Long-term recall | Compare lexical, vectors, fusion and optional reranking using the [memory protocol](memory.md). | Require correct source and effective date. Count abstentions separately from wrong answers. Never allow cross-owner results. |
| Action reliability | Interrupt before and after confirmation, edit the recipient, revoke access, lose the response after sending and restart. | No duplicate effects, silent failures, unauthorized sends or invented success. Every state is inspectable. |
| Reminders and focus | Change one deadline, mute for two hours, let a reminder become overdue, reboot and reconnect. | One correct alert or a visible explanation. No unintended permanent rule or automatic email. |
| Media and documents | Compare transcript-only answers with timestamped audio labels and original table cells. Include music behind speech. | A transcript alone cannot support music-duration claims. Require measured intervals, units and source references. |

**Proposed order for discussion.** Establish note quality and failure attribution first. Next validate the dated vault, revisions and deletion. Then test one read-only inbox workflow and one reversible draft before enabling any real send. In parallel, test whether live cues help consenting participants more than quick manual lookup. Defer hardware purchases, large orchestration services and fine-tuning until an observed failure justifies them.

## Adoption checks

The catalog includes permissive, copyleft, source-available and documentation-only projects. It is not a list of approved dependencies. Check the exact code revision, weights, training data, voices, optional plugins, commercial terms and redistribution obligations before shipping. For example, [openWakeWord](https://github.com/dscripka/openWakeWord/blob/main/README.md#L278) distinguishes its Apache code from noncommercial bundled models, [Denoiser](https://github.com/facebookresearch/denoiser/blob/main/README.md#L393) states noncommercial terms and [n8n](https://github.com/n8n-io/n8n/blob/master/README.md#L51) describes fair-code licensing. Recheck maintainership too. [Notifee](https://github.com/invertase/notifee/blob/main/README.md#L4) recommends migrating to Expo Notifications. Free source access does not establish free inference, API access or hosting.
