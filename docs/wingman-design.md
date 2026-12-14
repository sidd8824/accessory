# Wingman · From conversation to follow-through

**Proposed workflow for discussion.** The current web prototype and Python pilot demonstrate different pieces of this design. Real account actions, automatic speaker identification, the unified memory backend and physical accessory remain planned. No production service is implied.

**Product goal** — Help people remember what matters, catch avoidable mistakes and finish work while keeping them in control of when Wingman speaks and acts.

For Notion, create a code block, choose **Mermaid**, paste the [overview](wingman-workflow.mmd) without Markdown fences and choose **Preview**. The three detailed diagrams below can each go into their own Mermaid block under the overview.

## One conversation, several outcomes

> Deepraj says, “The supplier quoted ₹52,000. Wasn’t our approved budget ₹45,000? Hold the order.” Later you tell Wingman, “Ask him for a revised quote by Friday. Remind me three hours before the deadline.”

| Moment | What Wingman does | What you experience |
| --- | --- | --- |
| “The supplier quoted…” | Searches recent project notes locally while listening. Treats the transcript as provisional. | No interruption. |
| “Wasn’t our approved budget…” | Checks whether the saved number is the approved limit, whether the topic still matches and whether you need help. | If you hesitate, a subtle cue becomes available. A tap gives “Approved limit ₹45,000.” The source is available in the app. |
| “Hold the order.” | Keeps the quote, limit and hold separate. Links them to the same topic. | The note shows the ₹7,000 difference as a calculation. No order is placed or cancelled. |
| “Ask him…” | Resolves “him” against this session. If Deepraj and the supplier are both plausible, asks which one. Resolves whether Friday is the send date or reply deadline. | One clarification covers both uncertainties. Note-taking continues. |
| “Deepraj. I need his reply by 4 PM Friday.” | Checks the local date and zone, drafts the request and sets the requested reminder for 1 PM that Friday. | The reminder belongs only to this task. The draft waits for confirmation. |
| “Yes, send it.” | Checks the current draft, recipient, approval and account. Records the provider's result. | “Sent to Deepraj. I’ll remind you Friday at one.” This requires a confirmed send and a saved reminder. |
| A day later | Retrieves the dated summary and linked action history when asked “Where did we leave this?” | Reports the hold and follow-up. Checks for a reply only with inbox access. Without that check, reply status stays unknown. |

## 1. Listen and decide while the conversation is happening

Start a deliberate session with a visible recording state and immediate stop. Text can enter at the understanding step. A tap on a pending cue accepts that one cue. A separate direct-talk control or an explicit “talk to me” session addresses Wingman. A meeting participant saying “send it” is not enough.

```mermaid
flowchart TD
    A["Audio with consent"] --> B["Detect speech, language changes and speaker turns"]
    B --> C["Temporary words with timing and revision ID"]
    C --> D["Stable words trigger local lookup"]
    C --> E["Estimate speaker, addressee and possible intents"]
    D --> F["Revalidate with the complete thought"]
    E --> F
    F --> G["Cancel obsolete searches and offers"]
    G --> H["Start notes and direct requests independently when relevant"]
    G --> I{"Useful live help needed?"}
    I -->|No or unclear| X["Stay quiet"]
    I -->|Yes| J{"What evidence is needed?"}
    J -->|Personal| K{"Current, supported and unambiguous?"}
    K -->|No| X
    K -->|Yes| L["Offer a short cue"]
    J -->|Public| M{"General answers enabled and supported?"}
    M -->|No| X
    M -->|Yes| L
    L --> N{"Tapped in time and still relevant?"}
    N -->|No| X
    N -->|Yes| O["Show source or whisper 2 to 5 words"]
```

- **Recognition.** Compare Whisper Base, whisper.cpp with a larger Whisper model, Qwen3-ASR and Meta Omnilingual ASR on identical consented clips. Include Hindi, English, Hinglish, regional languages, names and numbers. Test streaming and final accuracy separately. Language coverage alone cannot pick a winner. Qwen's documented streaming path depends on vLLM. Keep the model replaceable.
- **Speakers.** Voice activity detection finds speech. Diarization groups turns. Optional enrollment estimates whether the owner spoke. Addressee detection estimates who was being asked. These are separate judgments. Never use pitch as a distance measurement. Keep overlaps and uncertain names unresolved. Offer temporary labels and user-approved corrections.
- **Speed.** Use the matching prefix of successive transcripts for quick retrieval. Keep the remaining words revisable. “Last week we discussed linked lists … actually, I mean the list of suppliers” must cancel the computer science match. End-of-turn revalidation may issue a fresh search. At tap, check the turn, answer, source revision and expiry again. Withdraw the offer if the user already answered correctly.
- **Two independent switches.** Saving meaningful questions can be on while live general answers are off. A question asking for someone's opinion creates no automatic public lookup. A missing private fact cannot be replaced by a web result. For a direct public request, use a focused query, cite the evidence and state gaps.

## 2. Build useful memory without storing the conversation

```mermaid
flowchart TD
    A["Completed thought"] --> B{"Useful information?"}
    B -->|Filler| X["Release temporary text"]
    B -->|Yes| C["Extract typed items with supporting segment IDs"]
    C --> D["Check names, values, units, negation and ownership"]
    D --> E{"Evidence supports the item?"}
    E -->|Uncertain| F["Mark for review and exclude from factual recall"]
    E -->|Yes| G["Compare related facts and dates"]
    G --> H["New fact, duplicate, confirmed change or conflict"]
    H --> I["Update the note and its source history"]
    F --> I
    I --> J["Summarize completed topics and open questions"]
    J --> K["Save a dated session summary if allowed"]
    K --> L["Refresh search indexes and reminders"]
    K --> X
    I -->|User edits or deletes| M["Invalidate linked results, drafts and stale cues"]
    M --> L
```

**Long sessions.** Keep a short temporary text window. Close a topic when the conversation moves on. Carry unresolved references and questions forward. Build the session summary from checked topic notes plus the underlying decisions, names and dates. Repeatedly summarizing an earlier summary can erase qualifications. A later correction revises the relevant block. Do not wait until the end of a meeting to capture every action.

**What appears in Notes.** Auto-save a compact card with a topic title, date, participants when known and counts. Expand it for summary, decisions, open and answered questions, assignments, owners, schedules, proposed commands, linked drafts, outcomes, uncertainties and suggested transcription corrections. Keep a later researched answer separate from an answer spoken in the room. Edit or delete an item individually. A timestamp explains when something was said but cannot replay discarded audio. Offer a retention period and pinning for summaries. In a temporary session, show the preview without saving it.

### Six kinds of memory, one set of source references

| Kind | Example | Lifetime and retrieval |
| --- | --- | --- |
| Working | An unfinished sentence and provisional match | Replace on revision. Release after processing. |
| Session | The particular emails returned for “sent to Deepraj last week” | Hold account, message IDs, versions, date range and selected items for follow-ups. Recheck access before reuse. |
| Episodic | “What did we decide yesterday?” | Dated topic and conversation summaries, with configurable retention and pinned items. |
| Semantic | A project's current budget and prior limits | Keep source, scope, effective dates, recorded date and certainty. Preserve history of confirmed changes. |
| Preferences | “Only remind me three hours before this deadline” | Apply to this deadline alone. Respect explicit expiry, scope and revocation. |
| Activity | Requested, drafted, approved, attempted, sent or unresolved | Search by person, service, time and outcome. Distinguish the draft date from the send date. |

These are logical roles. A single local SQLite vault can support several of them. Start with full-text search. Test combining keyword and semantic ranks, then rerank a small shortlist only if it helps. Filter by user, project, dates and active sources before ranking. Follow relationships when a question needs multiple sources. Session state resolves “those emails.” Retrieval finds the passages that support “what did I promise?” Neither operation requires retraining a model.

**Memory update rules.** Link corroborating evidence to an existing fact. Copies of one email count once. Close the old validity interval only for a confirmed replacement with matching scope. Keep unresolved competitors visible and suppress disputed answers. A backdated note can change our reconstruction of May without changing what Wingman actually knew in May. Deleting a source removes derived search entries, queued updates and pending offers. A dependent draft needs review again. An already delivered message cannot be recalled by deleting a note.

## 3. Handle commands, use skills and reflect

```mermaid
flowchart TD
    A["Direct request or accepted suggestion"] --> B["Resolve goal, scope, references and constraints"]
    B --> C{"Enough information and access?"}
    C -->|No| D["Explain blocker and save progress"]
    D -->|Clarified or restored| B
    D -->|Cancelled| Z["Record outcome"]
    C -->|Yes| E["Select trusted skills and tools"]
    E --> F["Review the plan and gather evidence"]
    F --> G["Prepare an answer, draft or proposed action"]
    G --> H{"Checks and critique pass?"}
    H -->|Correctable within limit| F
    H -->|Still uncertain| D
    H -->|Yes| I{"External change?"}
    I -->|No| J["Return evidence or draft"]
    J --> Z
    I -->|Yes| K["Read back exact effect and ask for approval"]
    K -->|No| Z
    K -->|Silence or unclear| D
    K -->|Changed details| B
    K -->|Valid yes| L["Recheck approval and record operation ID"]
    L --> M["Attempt action and verify provider result"]
    M -->|Verified or failed| Z
    M -->|Unknown| N["Reconcile before retrying"]
    N -->|Unresolved| D
    N -->|Resolved| Z
```

**Skills describe how to work. Tools perform individual operations.** A trusted skill declares its supported tasks, inputs, tool access, data sources, output format and checks. Discover an installed skill first. If none fits, explain the missing capability and offer a reviewed addition or a smaller deliverable. Never install arbitrary community instructions automatically. Prefer service APIs, then supported browser or OS controls. Treat phone navigation and visual action models as experiments with bounded steps and verified outcomes.

| Request | Skills and evidence | Critical check |
| --- | --- | --- |
| “Compare the brief and Deepraj’s emails” | Document parsing, table extraction and email retrieval | Compare the right revisions, units and sender direction. Cite both sources. |
| “How much music is in this video?” | Authorized media access and audio interval labeling | Captions alone cannot measure music. Combine overlapping intervals once. |
| “Sketch a preliminary plotting layout” | Location resolution, GIS, geometry and drawing export | Ask for surveyed boundaries and constraints. Label the result conceptual. |
| “What did you send this week?” | Activity search and authorized message lookup | Filter by actual send time and confirmed send state. Return openable records. |

**Reflection budget.** Run deterministic checks for amounts, dates, required fields, permissions and duplicate operations. Use a model critic for interpretation, omissions and competing evidence. A live cue takes the fast checks only. For a complex command, review the plan before tool use and the result before presentation. Start with one revision attempt, then ask or abstain. Criticism cannot establish delivery or grant permission. A provider acknowledging a send does not prove the recipient read it.

**Resume safely.** A voice reply belongs to one prompt, user, account, destination, draft revision, attachment set and expiry. A change requires new approval. An ambiguous voice cannot approve. Require stronger confirmation for sensitive operations. A blocked task can resume at the saved step. Never replay an uncertain external effect just because a process restarted.

## 4. Decide when to talk, learn and offer help

One communication manager handles live cues, command replies, reminders and failures. Stop and cancel take priority. Suppress speech while the user is speaking, avoid hearing Wingman's own voice, and hold personal audio if the earbud disconnects. A direct task can finish even when audio is deferred.

| Situation | Default response |
| --- | --- |
| Ambient meeting | Remain quiet. Offer help discreetly and require a tap before speaking. |
| “Talk to me” | Allow direct back-and-forth replies until stopped or timed out. This does not authorize external actions. |
| Short direct task | Give the result once. Avoid a separate acknowledgement for instant work. |
| Longer direct task | Brief acknowledgement, one meaningful update when warranted, then a concise verified result. Status available on demand. |
| Needs access | “I need you to reconnect Gmail.” Keep details and a resume action in Activity. Repeat once if enabled, then pause. |
| Slow response | A local timer can say “This is taking longer than expected.” Blame the network only with independent evidence. |
| Offline, microphone failure, low storage or unavailable model | Use local diagnostics and cached phrases or offline speech. Show which parts still work. |
| Focus period or missed deadline | Defer ordinary interruption. On return, group overdue work and offer help. Never invent an excuse or automatically send an extension request. |

Offer **Silent, Minimal, Balanced, Conversational and Detailed** modes. Balanced is the proposed default for direct tasks. Silent keeps issues visible and permits only the interruptions the user selected. The accessory button controls ambient reveal. Onboarding can collect language preferences, optional owner samples, accessibility choices and a playback check.

### Learning from outcomes

1. An explicit rule takes effect immediately within its scope. “Mute reminders for two hours” changes delivery until a specific time. It leaves deadlines intact.
2. Repeated edits or dismissals supply evidence for a suggestion. “Should I keep future project emails this short?” A user's yes saves an editable rule. A guest, quotation or model guess cannot create a personal rule.
3. Evaluate opportunities after relevant events such as a completed meeting, a changed deadline or a failed task. Identify the user's goal, check available skills, potential benefit, evidence, timing and recent dismissals. Offer at most one useful next step. Allow “later,” “never for this project” and undo.
4. Check the outcome. A rejected suggestion might be badly timed. Track acceptance and usefulness separately. Repeated failures become test cases. Consider fine-tuning only after measured errors persist despite better examples, retrieval or rules.

## 5. What to build and how to judge it

| Sequence | Repository lessons | Evidence needed to proceed |
| --- | --- | --- |
| 1. Notes and summaries | Omi, Meetily, Whisper, Qwen3-ASR, IndicLID, pyannote, SpeechBrain, JiWER | Compare human and machine transcripts through the same extractor. Test long sessions, overlapping speakers, script changes, amounts, dates, negations and missing facts. |
| 2. Shared memory and learning | SQLite, Mem0, Graphiti, LangMem, Letta, Cognee, LlamaIndex, Haystack, LongMemEval | Reconstruct a historical answer, correct it, delete it, then prove no stale result survives. Compare keyword, vector and combined retrieval. |
| 3. Live assistance | Whisper Streaming, Pipecat, LiveKit, Silero VAD | Compare stable-prefix lookup with final-only lookup. Measure time to useful cue, wrong interruptions, revoked cues and actual tap-to-audio delay. |
| 4. Assistant and skills | MCP, LangGraph, Agents SDK, Temporal, Playwright, AndroidWorld | Complete read-only analysis, then review a draft. Simulate changed approval, access loss, duplicate retries and missing receipts before real sends. |
| 5. Reminders and initiative | Tasks.org, APScheduler, Expo, Joplin, OpenTelemetry | Test reboot, travel, muted reminders, two devices and repeated dismissals. Measure useful suggestions and unwanted interruptions. |
| 6. Phone and wearable | Omi, React Native BLE, Capacitor BLE, Oboe | Test a physical tap, reconnect, audio routing, battery and comfort. Keep app controls available when the accessory disconnects. |

**Deferred by design.** Encryption, key establishment, cloud recovery, confidential computing and a dedicated pre-cloud privacy critic are a later design phase. Use synthetic or explicitly approved test data in this phase. Retain consent, temporary capture, scope checks, stop controls and action approval in the workflow. Review customer-data protection before any real multi-user rollout.

**Research trail** · [Repository field guide](research/catalog.md) · [Memory tests and implementation evidence](research/memory.md) · [Experiment plan and licensing caveats](research/README.md)
