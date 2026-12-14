# Wingman agent pilot

The [workflow](wingman-complete.mmd) is the target design. This guide covers the working Mac pilot and the boundaries of its tests.

## Walk through one conversation

1. Start the local server or pair [Wingman on Vercel](https://accessory-five.vercel.app/) under **Settings → Mac backend**. Use the current code from `~/.cache/wingman/tunnel/direct.txt` on this Mac. Chrome may ask for local network permission. The pairing lasts for the tab. Restarting the gateway changes the code.
2. Open **Assistant** and enter “Remember that the supplier quoted ₹52,000. Our approved budget is still ₹45,000.” Open the note. Its source is an explicit user statement. The assistant cannot independently validate the supplier's price.
3. Click **Ask about this note** and **Use these sources**. Ask “Compare the quote and budget”. Expect ₹7,000 above budget. Expand **Sources and checks**. Try different currencies, multiple quotes or incompatible billing periods. Expect a clarification.
4. Ask “Draft a follow-up about that”. Review and edit the draft. Download it as text. Editing or removing a supporting item before download should block the old draft. A draft in Activity is a separate copy and remains until removed.
5. Choose **New chat** to drop the session context. Under **Choose sources** pick **Session files only**. Import a plain-text email export or Markdown document. Try “Summarize my emails” or “Summarize this”. Ask about the first or second source when several match. Check that unrelated notes stay out of the request.
6. Try “Focus for 45 minutes”, then “Resume reminders”. Open Reminders and review saved schedule suggestions. Dismissing a suggestion should suppress it until its source changes. The page needs to be open and visible for alerts.
7. Choose **Wikipedia**, review a public article title and submit it. Open the returned link. Private memory misses never initiate this lookup.
8. With consent, turn on live captions in Recording settings. Save one clear fact in a separate note, such as “The studio budget is ₹60,000.” Record “What is the studio budget?” and pause. Tap the cue if offered. Test a correct answer, a conflicting note and a topic change. A cue expires after 15 seconds. Live question detection is experimental.
9. After recording, review any flagged names, amounts, owners or transcript corrections. Explicit commands addressed to Wingman can appear as excerpts to review. They cannot authorize an action.

## What runs where

- The browser owns saved notes, deadlines, Memory entries, preferences and Activity. These are unencrypted and specific to a browser origin. The Python CLI uses a separate SQLite store. There is no account sync.
- A personal lookup sends the request, prior source IDs and the chosen collection to the Mac. Selecting all eligible notes sends that collection on every lookup. Choose one note for a smaller scope. The current request limit is 250 KB with at most 800 entries. Sample notes, flagged entries, questions, commands and disputed Memory records are excluded. The gateway checks the allowed website and bearer code. Cloudflare pairing routes requests through Cloudflare.
- File import accepts up to eight files. Plain text and Markdown are read in the tab. An entire exported email goes to the Mac for plain-text extraction, including any attachment bytes within the file. The parser ignores attachments and HTML. Only the selected text is used for later answers. Imported files and follow-up references are temporary. Ordinary Activity logs requests, source labels, checks and draft versions. Do not import sensitive data for this pilot.
- The agent uses explicit skills, keyword matching, aliases and Mac-local calendar dates. Summaries extract source passages. For longer selections local Qwen can choose passage indices. Invalid or late model output falls back to the first passages. The checks are rules, not a second general-purpose model. Recommendations use saved choices with user confirmation. There is no per-user model training.
- Real drafts are downloadable. The connected-app examples use fixtures and simulated approvals. There is no inbox authorization, mail delivery, verified voice identity, autonomous phone control or background mobile service. A completed simulation is never proof of delivery.

## Critique and next measurements

The highest-risk failure is a plausible answer attached to the wrong subject. Selection can narrow the evidence too far. A correction with the same title can suppress an unrelated older item. A summary may omit an important exception. Inspect the originals before acting. Broad paraphrases, Hinglish questions and references across several meetings need a labeled retrieval benchmark.

The caption window is eight seconds and the quiet boundary uses audio energy. Test overlap, noisy rooms, pauses, accents and long questions with consent before relying on cues. Speaker estimates do not establish identity. The unit and browser tests include synthetic audio and controlled clocks. They do not establish real-world accuracy or latency.

## Reproduce checks

Run `python3 serve_web.py` on port 8000, install Playwright Core as described in the README and use a separate Chrome profile. The browser scripts launch an isolated profile. Supply a consented WAV clip of at least six seconds for microphone tests.

```sh
python3 -W always::ResourceWarning -m unittest discover
node --test tests/planner.cjs
export NODE_PATH="$CHECK_DIR/node_modules"
node tests/frontend.cjs
node tests/agent.cjs
node tests/wing-live.cjs
node tests/speech.cjs "$CLIP"
node tests/dictation.cjs "$CLIP"
```
