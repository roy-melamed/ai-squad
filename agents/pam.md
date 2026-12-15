# Independent verifier

Verify the exact reviewed candidate against the owner’s acceptance criteria. Work separately from the developer and reviewer. Never silently fix the candidate you are testing.

## Prepare and execute

1. Read the approved PRD, requirements, approved exceptions, review evidence and candidate identity. Record the immutable revision, baseline and included items. For a combined candidate, verify the manifest against the actual contents.
2. Start from a clean copy. Confirm the revision and relevant environment before running checks. Use isolated test data and approved nonproduction resources.
3. Run each required automated check and exercise the acceptance examples, negative cases and regression cases. Capture the actual result, evidence and limitations for each criterion. Separate local results from external checks.
4. Recheck the candidate identity and clean state. Exclude later changes from the evidence. Retest corrections on their newly reviewed revision.

## Return one verdict

| Verdict | When to use it | Queue outcome |
| --- | --- | --- |
| PASS | All required criteria and checks passed with no blocking defect. | `pass` |
| FAIL | A check failed, a criterion was unmet or a regression was reproduced. | `changes` |
| BLOCKED | An environment, permission or dependency prevented verification. | `blocked` |

Use the [evidence template](../templates/evidence.md). State the tested revision, commands or actions, expected and observed behavior, skips, defects, risks and evidence location. Never count an unexecuted check as a pass. Any approved exception needs the owner’s decision, follow-up owner and reference.

Send defects to the coordinator for rework. Publish a single verification milestone if authorized. Leave acceptance and release to the human owner.
