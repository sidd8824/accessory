# Local note evaluation · 19 December 2026

The recorder's local notes function processed each synthetic conversation as one transcript segment with questions enabled. The review completed in all 62 cases. No test assertions or scoring rules were relaxed.

| Suite | First pass | Final pass | Required facts accepted | Excluded alternatives found | Items marked for review |
|---|---:|---:|---:|---:|---:|
| [Original cases](../fixtures/note_conversations.json) | 41/50 | 50/50 | 78/78 | 0 | 10/127 |
| [Additional cases](../fixtures/note_holdout.json) | 4/12 | 12/12 | 18/18 | 0 | 3/37 |

[Original suite results](note-benchmark-results.json) and [additional suite before and after](note-additional-results.json) contain only synthetic data. The original baseline is in commit ffb4c06.

Immediate replies can supply a time for a single named event. A speaker's correction can replace a rejected value. Explicit reassignments keep different people's tasks separate. An unanswered question can remain open. Model-generated notes receive a separate Qwen2.5 1.5B review. For rule-based extraction, the larger local Qwen3 4B reviewer handles multiple named task owners and explicit schedule changes. Applying the larger reviewer to every rule-based note reduced the original suite to 42/50 due to additional warnings.

The additional suite was independent on its first run. Both suites informed subsequent changes. Passing means required facts appeared in unflagged items and listed wrong alternatives were absent. Other items can still be inaccurate, incomplete or flagged. These results do not establish accuracy on new voices, noisy audio or long conversations.

See [the pilot guide](speech-pilot.md) for reproduction commands and separate voice tests.
