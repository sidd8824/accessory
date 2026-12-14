# Wingman repository field guide

135 repositories screened on 14 December 2026. 24 entries link to implementation files and 111 to project documentation. The final column is a design suggestion for Wingman. A documentation review establishes what the project describes, not measured performance or compatibility. Links follow the upstream branch as retrieved and line numbers can drift. See the [memory study](memory.md) for additional pinned evidence. The survey reviews upstream files without running the candidate stacks.

## Comparable assistants and product boundaries

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [BasedHardware/omi](https://github.com/BasedHardware/omi) | [Source](https://github.com/BasedHardware/omi/blob/main/backend/models/conversation.py#L216) | Separate action items from a meeting. Keep derived notes and status, skip the raw conversation archive. |
| [Zackriya-Solutions/meetily](https://github.com/Zackriya-Solutions/meetily) | [README](https://github.com/Zackriya-Solutions/meetily/blob/main/README.md#L100) | Use a local meeting workflow as the baseline. Show which processor is running for each recording. |
| [screenpipe/screenpipe](https://github.com/screenpipe/screenpipe) | [README](https://github.com/screenpipe/screenpipe/blob/main/README.md#L74) | Treat capture, inference, synchronization and integrations as separate privacy decisions. Screen history is out of scope. |
| [OpenVoiceOS/ovos-core](https://github.com/OpenVoiceOS/ovos-core) | [README](https://github.com/OpenVoiceOS/ovos-core/blob/dev/README.md#L14) | An ordered skill pipeline is useful for explicit commands. Avoid putting intent classification ahead of live retrieval. |
| [Open-LLM-VTuber/Open-LLM-VTuber](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber) | [README](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/blob/main/README.md#L73) | Test whether Wingman hears its own spoken answer as a new request, especially over speakers. |
| [mediar-ai/terminator](https://github.com/mediar-ai/terminator) | [README](https://github.com/mediar-ai/terminator/blob/main/README.md#L76) | Desktop accessibility trees and DOM can help when an API is missing. Desktop capabilities do not imply phone access. |

## Speech streaming and when to interrupt

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [pipecat-ai/pipecat](https://github.com/pipecat-ai/pipecat) | [Source](https://github.com/pipecat-ai/pipecat/blob/main/src/pipecat/frames/frames.py#L680) | Give interim, final and interruption events different types. Interim text can drive a cache, never a command. |
| [livekit/agents](https://github.com/livekit/agents) | [Source](https://github.com/livekit/agents/blob/main/livekit-agents/livekit/agents/voice/agent_session.py#L361) | Precompute likely work while the speaker finishes. Cancel obsolete answers before audio queues. |
| [TEN-framework/ten-framework](https://github.com/TEN-framework/ten-framework) | [README](https://github.com/TEN-framework/ten-framework/blob/main/README.md#L62) | Replace VAD, turn detection and model inference independently. A pause can occur inside a thought. |
| [KoljaB/RealtimeSTT](https://github.com/KoljaB/RealtimeSTT) | [README](https://github.com/KoljaB/RealtimeSTT/blob/master/README.md#L3) | Benchmark the complete recognizer bundle with its chosen backend and model licenses. |
| [kyutai-labs/moshi](https://github.com/kyutai-labs/moshi) | [README](https://github.com/kyutai-labs/moshi/blob/main/README.md#L8) | Full duplex is a future conversation experiment. Keep a separate hard control for whether speech is allowed. |
| [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) | [Source](https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/stream.cpp#L20) | Tune rolling window, step and overlap together. Measure repeated words and laptop heat. |
| [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | [Source](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/transcribe.py#L289) | Compare previous-text conditioning and VAD on repeated phrases and quiet speech using identical weights. |
| [ufal/whisper_streaming](https://github.com/ufal/whisper_streaming) | [Source](https://github.com/ufal/whisper_streaming/blob/main/whisper_online.py#L396) | Commit only the common prefix of successive hypotheses. Retain a revisable tail for quick keyword lookup. |
| [ScienceIO/whisper_streaming_web](https://github.com/ScienceIO/whisper_streaming_web) | [README](https://github.com/ScienceIO/whisper_streaming_web/blob/main/README.md) | Give every socket its own stream state. Test reconnecting without duplicating the last sentence. |
| [collabora/WhisperLive](https://github.com/collabora/WhisperLive) | [README](https://github.com/collabora/WhisperLive/blob/main/README.md#L60) | Put client and session limits around any future transcription server. Estimate cost per active audio minute. |
| [openai/whisper](https://github.com/openai/whisper) | [Source](https://github.com/openai/whisper/blob/main/whisper/transcribe.py#L46) | Track silence and low-confidence signals. A fluent completion over silence is a failed test. |
| [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | [README](https://github.com/k2-fsa/sherpa-onnx/blob/master/README.md#L7) | Test a unified mobile inference stack for ASR and speakers before stitching together multiple runtimes. |
| [alphacep/vosk-api](https://github.com/alphacep/vosk-api) | [README](https://github.com/alphacep/vosk-api/blob/master/README.md) | Try a lightweight offline recognizer for constrained replies. Benchmark short yes/no against ordinary conversation. |

## Speakers, wake word and sound

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [pyannote/pyannote-audio](https://github.com/pyannote/pyannote-audio) | [Source](https://github.com/pyannote/pyannote-audio/blob/main/src/pyannote/audio/pipelines/speaker_diarization.py#L72) | Use exclusive segments to align words, retain overlap flags so attribution can remain unknown. |
| [m-bain/whisperX](https://github.com/m-bain/whisperX) | [README](https://github.com/m-bain/whisperX/blob/main/README.md#L250) | Alignment helps timestamps. Simultaneous voices still require explicit uncertain attribution. |
| [speechbrain/speechbrain](https://github.com/speechbrain/speechbrain) | [Source](https://github.com/speechbrain/speechbrain/blob/develop/speechbrain/inference/speaker.py#L61) | Calibrate owner similarity on held-out voices and devices. A score alone cannot authorize sending. |
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | [Source](https://github.com/snakers4/silero-vad/blob/master/src/silero_vad/utils_vad.py#L287) | Sweep silence thresholds on long pauses in Hindi and English. Keep enough pre-roll to preserve first words. |
| [facebookresearch/denoiser](https://github.com/facebookresearch/denoiser) | [README](https://github.com/facebookresearch/denoiser/blob/main/README.md#L393) | Compare enhancement on noisy recordings. CC-BY-NC terms rule out assuming commercial reuse. |
| [dscripka/openWakeWord](https://github.com/dscripka/openWakeWord) | [README](https://github.com/dscripka/openWakeWord/blob/main/README.md#L278) | Make wake activation optional. Apache code and CC BY-NC-SA bundled weights require separate decisions. |
| [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl) | [README](https://github.com/OHF-Voice/piper1-gpl/blob/main/README.md) | Evaluate offline cue latency and check GPL distribution obligations and each voice license. |
| [hexgrad/kokoro](https://github.com/hexgrad/kokoro) | [README](https://github.com/hexgrad/kokoro/blob/main/README.md#L44) | Test the Hindi voice on names, rupee amounts and code-switches. Score intelligibility at earbud volume. |
| [google/lyra](https://github.com/google/lyra) | [README](https://github.com/google/lyra/blob/main/README.md) | Compare low-bitrate speech compression against uncompressed audio for number and name errors. |
| [microsoft/onnxruntime](https://github.com/microsoft/onnxruntime) | [README](https://github.com/microsoft/onnxruntime/blob/main/README.md) | Profile shared model runtime memory before shipping separate engines for every task. |

## Notes, model output and documents

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines) | [README](https://github.com/dottxt-ai/outlines/blob/main/README.md#L7) | Constrain output to explicit note types with optional fields for unknown owners and dates. |
| [guardrails-ai/guardrails](https://github.com/guardrails-ai/guardrails) | [README](https://github.com/guardrails-ai/guardrails/blob/main/README.md#L28) | Validate referenced amounts and dates after parsing. A well-formed fabrication still fails. |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | [README](https://github.com/ggml-org/llama.cpp/blob/master/README.md#L7) | Use a quantized local inference baseline. Measure cold model load separately from generation. |
| [ml-explore/mlx-lm](https://github.com/ml-explore/mlx-lm) | [README](https://github.com/ml-explore/mlx-lm/blob/main/README.md#L4) | Compare Apple Silicon inference on the current laptop. Keep an independent portable inference contract. |
| [huggingface/transformers.js](https://github.com/huggingface/transformers.js) | [Source](https://github.com/huggingface/transformers.js/blob/main/packages/transformers/src/pipelines.js#L71) | Keep a browser worker for public demos. Test memory pressure and first model download on mobile. |
| [openai/openai-structured-outputs-samples](https://github.com/openai/openai-structured-outputs-samples) | [README](https://github.com/openai/openai-structured-outputs-samples/blob/main/README.md) | Separate typed model output from the component rendering each note. |
| [mozilla-ai/any-llm](https://github.com/mozilla-ai/any-llm) | [README](https://github.com/mozilla-ai/any-llm/blob/main/README.md) | Keep one provider interface with explicit capability flags for structured output, privacy and streaming. |
| [microsoft/markitdown](https://github.com/microsoft/markitdown) | [README](https://github.com/microsoft/markitdown/blob/main/README.md#L9) | Convert approved files into searchable sections. Carry document identity and revision into each citation. |
| [laurent22/joplin](https://github.com/laurent22/joplin) | [Source](https://github.com/laurent22/joplin/blob/dev/packages/lib/services/RevisionService.ts#L123) | Keep revision history for user corrections. Apply a retention policy to old versions as well. |
| [standardnotes/app](https://github.com/standardnotes/app) | [README](https://github.com/standardnotes/app/blob/main/README.md#L3) | Design key recovery before offering encrypted sync. Lost keys must have a documented outcome. |
| [AppFlowy-IO/AppFlowy](https://github.com/AppFlowy-IO/AppFlowy) | [README](https://github.com/AppFlowy-IO/AppFlowy/blob/main/README.md) | Try editable blocks with permanent IDs for actions, questions and decisions. |
| [toeverything/AFFiNE](https://github.com/toeverything/AFFiNE) | [README](https://github.com/toeverything/AFFiNE/blob/canary/README.md#L13) | Give the same source several views without copying facts into independent cards. |
| [actualbudget/actual](https://github.com/actualbudget/actual) | [README](https://github.com/actualbudget/actual/blob/master/README.md#L7) | Study offline updates on sensitive records. Reconcile by durable record ID before adding cloud accounts. |

## Storage and sync

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [sqlcipher/sqlcipher](https://github.com/sqlcipher/sqlcipher) | [README](https://github.com/sqlcipher/sqlcipher/blob/master/README.md#L3) | Encrypt the native database and manage keys through the OS. Check exports and backups separately. |
| [powersync-ja/powersync-js](https://github.com/powersync-ja/powersync-js) | [README](https://github.com/powersync-ja/powersync-js/blob/main/README.md#L5) | Evaluate a local SQLite replica once cross-device access matters. Verify revoked access removes its local copy. |
| [pubkey/rxdb](https://github.com/pubkey/rxdb) | [README](https://github.com/pubkey/rxdb/blob/master/README.md#L6) | Use observable queries so a deletion updates open lists and active suggestions. |
| [automerge/automerge](https://github.com/automerge/automerge) | [README](https://github.com/automerge/automerge/blob/main/README.md#L11) | Merge concurrent edits to shared text. Two conflicting budget values still need a choice. |
| [yjs/yjs](https://github.com/yjs/yjs) | [README](https://github.com/yjs/yjs/blob/main/README.md#L4) | Test collaborative blocks only when shared editing becomes a requirement. Never merge two approvals. |
| [dexie/Dexie.js](https://github.com/dexie/Dexie.js) | [README](https://github.com/dexie/Dexie.js/blob/master/README.md#L9) | Move browser records out of whole-array localStorage writes into transactional IndexedDB updates. |
| [supabase/supabase](https://github.com/supabase/supabase) | [README](https://github.com/supabase/supabase/blob/master/README.md#L57) | Test tenant separation and access policies with two accounts before enabling any hosted personal data. |

## Reminders, mobile and accessory

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [tasks/tasks](https://github.com/tasks/tasks) | [Source](https://github.com/tasks/tasks/blob/main/app/src/main/AndroidManifest.xml#L535) | Reconcile pending reminders after a reboot. Store stable IDs so recovery cannot double the alerts. |
| [super-productivity/super-productivity](https://github.com/super-productivity/super-productivity) | [README](https://github.com/super-productivity/super-productivity/blob/master/README.md#L5) | Separate planning from interruptions. Give each task a focus override and a visible next reminder. |
| [expo/expo](https://github.com/expo/expo) | [Source](https://github.com/expo/expo/blob/main/packages/expo-notifications/src/scheduleNotificationAsync.ts#L78) | Keep native notification identifiers so changing a deadline cancels the old alert. |
| [capacitor-community/bluetooth-le](https://github.com/capacitor-community/bluetooth-le) | [README](https://github.com/capacitor-community/bluetooth-le/blob/main/README.md#L64) | Prototype a button service with subscription and reconnect handling if using a web wrapper. |
| [dotintent/react-native-ble-plx](https://github.com/dotintent/react-native-ble-plx) | [README](https://github.com/dotintent/react-native-ble-plx/blob/master/README.md#L15) | If using React Native, test discovery, disconnect and pairing on both phone platforms. BLE controls do not guarantee headset audio. |
| [invertase/notifee](https://github.com/invertase/notifee) | [README](https://github.com/invertase/notifee/blob/main/README.md#L4) | The maintainers recommend migration to Expo Notifications. Avoid starting a new dependency here. |
| [wanasit/chrono](https://github.com/wanasit/chrono) | [README](https://github.com/wanasit/chrono/blob/master/README.md#L104) | Resolve relative times against recording time and zone. Ask which Friday when interpretation matters. |
| [agronholm/apscheduler](https://github.com/agronholm/apscheduler) | [Source](https://github.com/agronholm/apscheduler/blob/master/src/apscheduler/_structures.py#L41) | Define how late a missed job may run and collapse repeated reminders after sleep. |
| [binwiederhier/ntfy](https://github.com/binwiederhier/ntfy) | [README](https://github.com/binwiederhier/ntfy/blob/main/README.md#L3) | Send minimal notification payloads via an authenticated channel. Avoid exposing private deadline text on a lock screen. |

## Measurement

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | [README](https://github.com/promptfoo/promptfoo/blob/main/README.md#L12) | Compare prompts against fixed cases and fail a release on unsupported claims. |
| [Arize-ai/phoenix](https://github.com/Arize-ai/phoenix) | [README](https://github.com/Arize-ai/phoenix/blob/main/README.md#L59) | Trace retrieval failures separately from generation. Keep private content out of shared telemetry. |
| [langfuse/langfuse](https://github.com/langfuse/langfuse) | [README](https://github.com/langfuse/langfuse/blob/main/README.md#L81) | Store the prompt version with each evaluation to explain changing results. |
| [confident-ai/deepeval](https://github.com/confident-ai/deepeval) | [README](https://github.com/confident-ai/deepeval/blob/main/README.md#L9) | Use semantic judgments for summary coverage only after deterministic fact checks. |
| [open-telemetry/opentelemetry-js](https://github.com/open-telemetry/opentelemetry-js) | [README](https://github.com/open-telemetry/opentelemetry-js/blob/main/README.md#L60) | Measure audio end, stable phrase, source fetch, cue ready, tap and first audible output independently. |
| [microsoft/playwright](https://github.com/microsoft/playwright) | [README](https://github.com/microsoft/playwright/blob/main/README.md#L45) | Extend the existing browser tests with reloads, permission denial and two tabs. |
| [dequelabs/axe-core](https://github.com/dequelabs/axe-core) | [README](https://github.com/dequelabs/axe-core/blob/develop/README.md#L8) | Check accessible names, focus and contrast automatically, then test speech and keyboard interactions manually. |

## Memory and retrieval

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [mem0ai/mem0](https://github.com/mem0ai/mem0) | [Source](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py#L1960) | Expose inspectable memory changes. A deleted fact needs downstream index cleanup. |
| [getzep/graphiti](https://github.com/getzep/graphiti) | [Source](https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py#L91) | Keep validity dates separate from insertion dates. Query past decisions at the requested date. |
| [letta-ai/letta](https://github.com/letta-ai/letta) | [README](https://github.com/letta-ai/letta/blob/main/README.md#L5) | The project points developers to its current codebase. Borrow the stateful agent concept and verify the active package before adoption. |
| [topoteretes/cognee](https://github.com/topoteretes/cognee) | [README](https://github.com/topoteretes/cognee/blob/main/README.md#L42) | Test entity links only on questions needing multiple relationships. Measure the work to correct a bad link. |
| [langchain-ai/langmem](https://github.com/langchain-ai/langmem) | [README](https://github.com/langchain-ai/langmem/blob/main/README.md#L62) | Distinguish session-only context from durable user facts and rules. |
| [supermemoryai/supermemory](https://github.com/supermemoryai/supermemory) | [README](https://github.com/supermemoryai/supermemory/blob/main/README.md#L207) | Model hosted retrieval as a separate data destination requiring consent. |
| [memodb-io/Acontext](https://github.com/memodb-io/Acontext) | [README](https://github.com/memodb-io/Acontext/blob/main/README.md#L66) | Learn from task outcomes using redacted event summaries. Raw conversation ingestion conflicts with the notes-only choice. |
| [asg017/sqlite-vec](https://github.com/asg017/sqlite-vec) | [README](https://github.com/asg017/sqlite-vec/blob/main/README.md#L11) | Prototype local vector lookup in a replaceable index. Upstream warns of pre-v1 changes. |
| [qdrant/qdrant](https://github.com/qdrant/qdrant) | [README](https://github.com/qdrant/qdrant/blob/master/README.md) | Evaluate filtered vector search if the vault outgrows local storage. Enforce owner scope before ranking. |
| [pgvector/pgvector](https://github.com/pgvector/pgvector) | [Source](https://github.com/pgvector/pgvector/blob/master/src/vector.c#L609) | Consider Postgres vectors if already using Postgres. Similarity cannot validate a date or currency. |
| [run-llama/llama_index](https://github.com/run-llama/llama_index) | [README](https://github.com/run-llama/llama_index/blob/main/README.md) | Make retrieval, synthesis and citation independently testable. |
| [deepset-ai/haystack](https://github.com/deepset-ai/haystack) | [README](https://github.com/deepset-ai/haystack/blob/main/README.md) | Keep lexical and semantic retrievers parallel and compare against each alone. |
| [AnswerDotAI/RAGatouille](https://github.com/AnswerDotAI/RAGatouille) | [README](https://github.com/AnswerDotAI/RAGatouille/blob/main/README.md#L3) | Run late interaction reranking on a small shortlist only if it fixes measured errors. |
| [xiaowu0162/LongMemEval](https://github.com/xiaowu0162/LongMemEval) | [README](https://github.com/xiaowu0162/LongMemEval/blob/main/README.md#L25) | Evaluate abstention and time-dependent answers alongside simple fact lookup. |
| [jitsi/jiwer](https://github.com/jitsi/jiwer) | [README](https://github.com/jitsi/jiwer/blob/master/README.md#L52) | Include silence references in speech testing and count inserted words. |
| [rapidfuzz/RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | [README](https://github.com/rapidfuzz/RapidFuzz/blob/main/README.md) | Offer fuzzy contact candidates. Ask before merging similar names or choosing an email recipient. |

## Commands, permission and durable work

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [langchain-ai/langgraph](https://github.com/langchain-ai/langgraph) | [Source](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/types.py#L969) | Represent a blocker as a resumable step. Prevent a resumed step from repeating earlier effects. |
| [openai/openai-agents-python](https://github.com/openai/openai-agents-python) | [Source](https://github.com/openai/openai-agents-python/blob/main/src/agents/run_state.py#L1200) | Bind approval to a specific tool call, exact arguments and draft revision. Expire it on edits. |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) | [README](https://github.com/pydantic/pydantic-ai/blob/main/README.md#L249) | Use typed tool inputs and outputs before investing in a workflow platform. |
| [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk) | [README](https://github.com/modelcontextprotocol/python-sdk/blob/main/README.md#L20) | Keep tool discovery separate from permission to invoke tools. Pin a protocol and SDK version. |
| [temporalio/sdk-python](https://github.com/temporalio/sdk-python) | [Source](https://github.com/temporalio/sdk-python/blob/main/temporalio/common.py#L53) | Limit retries by operation. Reconcile an uncertain send result before another attempt. |
| [n8n-io/n8n](https://github.com/n8n-io/n8n) | [README](https://github.com/n8n-io/n8n/blob/master/README.md#L51) | Study connector patterns. Review Sustainable Use and Enterprise terms before embedding. |
| [activepieces/activepieces](https://github.com/activepieces/activepieces) | [README](https://github.com/activepieces/activepieces/blob/main/README.md#L2) | Package connectors as independently testable operations with sample data and narrowly scoped access. |
| [browser-use/browser-use](https://github.com/browser-use/browser-use) | [Source](https://github.com/browser-use/browser-use/blob/main/browser_use/agent/service.py#L79) | Limit steps and time for browser tasks. Pause if the page no longer matches the intended target. |
| [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp) | [README](https://github.com/microsoft/playwright-mcp/blob/main/README.md#L3) | Prefer accessible descriptions over guessed coordinates. Verify the updated UI after each action. |
| [google-research/android_world](https://github.com/google-research/android_world) | [README](https://github.com/google-research/android_world/blob/main/README.md#L19) | Test phone tasks in an emulator with known initial and final states. A screenshot alone cannot prove success. |
| [googleapis/google-api-python-client](https://github.com/googleapis/google-api-python-client) | [Source](https://github.com/googleapis/google-api-python-client/blob/main/googleapiclient/http.py#L81) | Network retryability differs from whether repeating a business operation is safe. Track provider IDs. |
| [microsoftgraph/msgraph-sdk-python](https://github.com/microsoftgraph/msgraph-sdk-python) | [README](https://github.com/microsoftgraph/msgraph-sdk-python/blob/main/README.md#L5) | Keep Microsoft and Google message IDs and account scopes distinct. |
| [automaapp/automa](https://github.com/automaapp/automa) | [README](https://github.com/AutomaApp/automa/blob/main/README.md) | Compare repeatable browser workflows with an autonomous agent for a stable, repetitive read-only task. |

## Web, calendar and external evidence

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [searxng/searxng](https://github.com/searxng/searxng) | [Source](https://github.com/searxng/searxng/blob/master/searx/webapp.py#L641) | Route only the approved public query to search. A self-hosted endpoint still contacts other providers. |
| [unclecode/crawl4ai](https://github.com/unclecode/crawl4ai) | [README](https://github.com/unclecode/crawl4ai/blob/main/README.md) | Reserve rendered-page extraction for content that needs it. Respect site permissions and resource limits. |
| [adbar/trafilatura](https://github.com/adbar/trafilatura) | [README](https://github.com/adbar/trafilatura/blob/master/README.md) | Extract article text and keep the source URL, timestamp and supporting passage. |
| [jdepoix/youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api) | [README](https://github.com/jdepoix/youtube-transcript-api/blob/master/README.md#L30) | Label manual versus automatic captions. A missing caption interval cannot establish music duration. |
| [PyGithub/PyGithub](https://github.com/PyGithub/PyGithub) | [README](https://github.com/PyGithub/PyGithub/blob/main/README.md#L6) | Use repository issue IDs as stable references in project follow-ups. |
| [icalendar/icalendar](https://github.com/icalendar/icalendar) | [README](https://github.com/icalendar/icalendar/blob/main/README.md) | Round-trip calendar event IDs, recurrence exceptions and time zones before offering calendar writes. |
| [github/github-mcp-server](https://github.com/github/github-mcp-server) | [README](https://github.com/github/github-mcp-server/blob/main/README.md#L497) | Enforce read-only tool subsets at the connector. A user preference alone cannot secure a write tool. |
| [louislam/uptime-kuma](https://github.com/louislam/uptime-kuma) | [README](https://github.com/louislam/uptime-kuma/blob/master/README.md) | Track provider health separately from command outcome so an outage can be explained. |

## Hinglish, speech quality and multimodal experiments

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [AI4Bharat/IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) | [README](https://github.com/AI4Bharat/IndicTrans2/blob/main/README.md#L5) | Generate a translated view only on request. Keep the original reviewed note authoritative. |
| [AI4Bharat/IndicLID](https://github.com/AI4Bharat/IndicLID) | [README](https://github.com/AI4Bharat/IndicLID/blob/master/README.md#L11) | Try language detection on mixed-script text spans. Never force a whole meeting into one language. |
| [AI4Bharat/IndicXlit](https://github.com/AI4Bharat/IndicXlit) | [README](https://github.com/AI4Bharat/IndicXlit/blob/master/README.md#L3) | Index alternate spellings of Hindi terms in Roman and Devanagari scripts without rewriting contact names. |
| [AI4Bharat/IndicVoices](https://github.com/AI4Bharat/IndicVoices) | [README](https://github.com/AI4Bharat/IndicVoices/blob/master/README.md#L13) | Use permitted spontaneous speech as a supplement. Collect a separate consented code-switch test set. |
| [speechbrain/benchmarks](https://github.com/speechbrain/benchmarks) | [README](https://github.com/speechbrain/benchmarks/blob/main/README.md#L18) | Retest English whenever a Hindi speech model or normalization rule changes. |
| [QwenLM/Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) | [README](https://github.com/QwenLM/Qwen3-ASR/blob/main/README.md#L82) | Compare the 0.6B and 1.7B ASR models against Whisper on identical Hinglish clips. Both languages are listed, mixed-language accuracy remains unknown. |
| [QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | [README](https://github.com/QwenLM/Qwen3-TTS/blob/main/README.md#L16) | Benchmark short phrase generation with stock voices only. Verify language coverage separately. |
| [wenet-e2e/wespeaker](https://github.com/wenet-e2e/wespeaker) | [README](https://github.com/wenet-e2e/wespeaker/blob/master/README.md#L15) | Compare speaker embeddings across rooms, microphones and days. Score unknown-person rejection. |
| [pyannote/pyannote-metrics](https://github.com/pyannote/pyannote-metrics) | [README](https://github.com/pyannote/pyannote-metrics/blob/main/README.md#L3) | Measure missed speech, false alarms and speaker swaps independently. |
| [HumanSignal/label-studio](https://github.com/HumanSignal/label-studio) | [README](https://github.com/HumanSignal/label-studio/blob/develop/README.md#L12) | Have two reviewers label speaker turns, names, amounts and obligations on permitted clips. |
| [argilla-io/argilla](https://github.com/argilla-io/argilla) | [README](https://github.com/argilla-io/argilla/blob/develop/README.md#L2) | The maintainers flag limited new development. Keep annotation exports portable. |
| [openai/evals](https://github.com/openai/evals) | [README](https://github.com/openai/evals/blob/main/README.md#L87) | Turn real failure reports into repeatable regression cases using fictional replacements. |
| [docling-project/docling](https://github.com/docling-project/docling) | [README](https://github.com/docling-project/docling/blob/main/README.md#L36) | Preserve table row and column headings when extracting figures from a workplace report. |
| [infiniflow/ragflow](https://github.com/infiniflow/ragflow) | [README](https://github.com/infiniflow/ragflow/blob/main/README.md#L72) | Check whether document parsing improves evidence retrieval before adopting a larger service. |
| [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) | [README](https://github.com/yt-dlp/yt-dlp/blob/master/README.md#L16) | Consider metadata for user-authorized media only. Respect platform terms and access rights. |
| [librosa/librosa](https://github.com/librosa/librosa) | [README](https://github.com/librosa/librosa/blob/main/README.md) | Use audio features and labeled intervals to validate music detection. Speech and music can overlap. |
| [openai/CLIP](https://github.com/openai/CLIP) | [README](https://github.com/openai/CLIP/blob/main/README.md#L39) | Compare scene embeddings for locating a slide. Read the numbers from the original slide. |
| [QwenLM/Qwen2.5-Omni](https://github.com/QwenLM/Qwen2.5-Omni) | [README](https://github.com/QwenLM/Qwen2.5-Omni/blob/main/README.md#L64) | Compare multimodal answers against separate transcription and extraction on an approved short clip. |
| [QwenLM/Qwen3-Omni](https://github.com/QwenLM/Qwen3-Omni) | [README](https://github.com/QwenLM/Qwen3-Omni/blob/main/README.md#L16) | Test whether jointly processing audio and images improves a task enough to justify its memory cost. |

## Phone, authentication and policy

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [google/oboe](https://github.com/google/oboe) | [README](https://github.com/google/oboe/blob/main/README.md#L5) | Measure capture latency and audio routing on Android before writing a custom audio engine. |
| [google-ai-edge/mediapipe](https://github.com/google-ai-edge/mediapipe) | [README](https://github.com/google-ai-edge/mediapipe/blob/master/README.md#L6) | Prototype on-device processing of one selected image before any continuous vision work. |
| [esphome/esphome](https://github.com/esphome/esphome) | [README](https://github.com/esphome/esphome/blob/dev/README.md) | Use a simple physical button prototype to test tap ergonomics ahead of custom hardware. |
| [home-assistant/android](https://github.com/home-assistant/android) | [README](https://github.com/home-assistant/android/blob/main/README.md#L17) | Offer quick actions and a persistent stop control through OS surfaces. |
| [bitwarden/clients](https://github.com/bitwarden/clients) | [README](https://github.com/bitwarden/clients/blob/main/README.md) | Study client boundaries and device lock behavior. Never store integration secrets with ordinary notes. |
| [open-policy-agent/opa](https://github.com/open-policy-agent/opa) | [README](https://github.com/open-policy-agent/opa/blob/main/README.md#L5) | Evaluate permission rules separately from model prompts. Test default denial on unknown actions. |
| [openfga/openfga](https://github.com/openfga/openfga) | [README](https://github.com/openfga/openfga/blob/main/README.md) | Introduce relationship-based access only if shared workspaces require it. Test removal from a team. |
| [MasterKale/SimpleWebAuthn](https://github.com/MasterKale/SimpleWebAuthn) | [README](https://github.com/MasterKale/SimpleWebAuthn/blob/master/README.md) | Use a device-backed WebAuthn challenge for sensitive confirmation. Bind it to one immutable action. |
| [keycloak/keycloak](https://github.com/keycloak/keycloak) | [README](https://github.com/keycloak/keycloak/blob/main/README.md#L14) | Centralize identity if cross-device accounts become necessary. Account login and action approval remain separate. |
| [google-ai-edge/LiteRT](https://github.com/google-ai-edge/LiteRT) | [README](https://github.com/google-ai-edge/LiteRT/blob/main/README.md#L7) | Measure model startup, memory and battery drain on a real midrange phone. |

## Routing alternatives

| Repository | Evidence | Wingman takeaway or experiment |
|---|---|---|
| [RasaHQ/rasa](https://github.com/RasaHQ/rasa) | [README](https://github.com/RasaHQ/rasa/blob/3.6.x/README.md) | Keep explicit stop and cancel commands deterministic even if broader intent recognition is uncertain. |
| [crewAIInc/crewAI](https://github.com/crewAIInc/crewAI) | [README](https://github.com/crewAIInc/crewAI/blob/main/README.md#L56) | Test multiple specialist agents only on tasks where independent checks add value. Count each extra call. |
| [google/adk-python](https://github.com/google/adk-python) | [README](https://github.com/google/adk-python/blob/main/README.md#L49) | Use separate capabilities for mail, files and scheduling behind one conversational interface. |
| [openai/swarm](https://github.com/openai/swarm) | [README](https://github.com/openai/swarm/blob/main/README.md#L6) | Study handoffs as a concept. The README directs new development to the Agents SDK. |
