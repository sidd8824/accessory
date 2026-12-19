# Local note evaluation · 19 December 2026

The [50 development cases](../fixtures/note_conversations.json) were run through the same local notes function as the recorder with questions enabled. Each input was a single transcript segment. The run used Qwen3 4B for residual extraction and Qwen2.5 1.5B for a second review. The latter completed on all 50 cases. The [full results](note-benchmark-results.json) contain synthetic cases only.

| Category | Conversations passing all checks | Required facts accepted without warning | Matches for an excluded alternative |
|---|---:|---:|---:|
| Ownership | 10/10 | 17/17 | 0 |
| Schedules | 6/10 | 14/18 | 0 |
| Amounts | 10/10 | 20/20 | 0 |
| Corrections | 6/10 | 7/10 | 3 |
| Questions | 9/10 | 12/13 | 0 |
| Overall | 41/50 | 70/78 | 3 |

The scorer returned a nonzero exit because nine conversations missed at least one strict assertion. Eighteen of 127 items carried review flags. Three excluded alternatives appeared as historical or negated wording in the courier, bird and trophy examples. The grader penalizes any mention of these terms, even when a sentence explains the correction. Three schedules linked a bare reply to the preceding question and required review. The webcast schedule lost the event label. The aisle correction and one Hindi question also needed review.

These cases informed implementation changes. Use a fresh set of voices, accents, topics, revisions and longer multi-speaker conversations before estimating general accuracy. This test does not evaluate audio, omissions beyond the specified assertions, or the safety of taking real-world actions. See [the pilot guide](speech-pilot.md) for reproduction instructions.
