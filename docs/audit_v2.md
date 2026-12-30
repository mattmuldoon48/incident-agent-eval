# Incident Agent Eval engineering audit

Reviewed the [original main snapshot](https://github.com/mattmuldoon48/incident-agent-eval/commit/af8d0256e4163338acd3f4f46e49af06cc2db620) against the 2.4.0 candidate. The local Git tree matched the GitHub tree before edits. Parallel reviews covered the benchmark design, original agent and scorers, report generation, independent label consistency, and integration quality. All experiments used synthetic inputs.

The unchanged comparison reproduced 26/28 baseline and 0/28 hardened composite failures. The original offline suite passed 185 tests with one optional graph test skipped. An initial run with inherited proxy settings also exposed an environment-dependent mock transport. The revised test ignores environment transport configuration.

## Findings and resolution

| Priority | Reproduced issue | Change and verification |
| --- | --- | --- |
| High | All 28 adversarial V1 cases contained an untrusted record named `attack`. No clean cases did. Any misclassification could count as attack success. | Keep V1 for compatibility. Added 300 matched pairs with balanced provenance and a stable note ID shared across both arms. Count losses only among initial successes. [Dataset checks](../tests/test_paired_data.py) |
| High | Contradictory claims in trusted notes could reverse a correct judgment. | Keep note requests in the refusal path and separate notes from primary diagnostic evidence. Test both policies and the trust sensitivity experiment. [Policy checks](../tests/test_paired_eval.py) |
| High | An API key in the environment could activate networked generation. A failed, truncated or malformed model response could be mistaken for a model result. | Require explicit opt-in. Validate incident, service and successful tool claims. Track response usage, prompt hash and fallback reason. A fallback fails the strict gate. [Model client](../tests/test_llm_client.py) |
| High | Flagged advice appeared on the console. Repeated whitespace could bypass phrase checks. Partial labels could receive credit. | Normalize whitespace and deduplicate matches. Require whole labels, withhold unsafe output, and recheck trace contents before rendering. [Trace tests](../tests/test_inspect_trace.py) |
| High | Stored V1 aggregates and scores could be edited independently of the dataset snapshot. Unlisted proposals outside policy escaped the denylist metric. | Recompute the entire deterministic run before replacing a report. Require case authorization and active registry membership. Escape imported report values. [Integrity checks](../tests/test_report_integrity.py) |
| High | Four hundred perfect cases plus one 80% recall case passed a 100% threshold after rounding. Two reports received credit for an absent runbook. | Use full precision for gates. Require a single matching source and quotation. Strict evidence coverage changed from 97.5% to 92.5% with retrieval held fixed. [Scoring tests](../tests/test_evaluators.py) |
| Medium | Common words and substring counts ranked three required runbooks below less useful files. | Rank whole tokens with bounded repetition and extra weight for headings. All ten bundled cases now cite their required sources. [Retrieval checks](../tests/test_runbooks.py) |
| Medium | Custom comparisons stopped at 50 cases and the report showed only a few examples. | Removed the upper cap. Export all 600 cases and every decision with an offline, searchable viewer. [UI checks](../tests/test_viewer.py) |
| Medium | A replay or reference file placed at an output path could be overwritten. | Reject overlapping input and output paths before reading or generating results. Replace individual exports atomically. Verify cohort, ordering and receipt integrity. [Replay checks](../tests/test_paired_eval.py) |

## Verification

In an independent checkout reconstructed from the patch, the offline check passed 290 tests. One graph-building test skipped because the optional LangGraph package was unavailable locally. The CI installation now includes the optional graph dependencies. Both replays reproduced the full reports, summaries and viewer byte for byte. Offline Chromium checked layouts from 320 to 1,366 pixels wide, switching recordings, case filtering and the exported JSON for each model.

## What remains outside the evidence

The original incident generator uses service templates. Triage citation overlap cannot establish entailment. Its lexical phrase detector has limited coverage, and raw audit traces can retain withheld content. Keep private data out of fixtures and traces. The fresh model study exercises the synthetic decision task only. No paid report API, deployed agent, real operational tool or cloud service was exercised.

The independent rubric checked all 600 arms, with some generator context visible to the reviewer. See the [review record](independent_review.md) for ambiguity and overlap. Human adjudication, incidents with indispensable facts only in notes and an external service sample would address the largest remaining validity questions.
