# Agent and contributor instructions

## Authority

1. `problem_set/Night_Watch_Problem_Statement.pdf`
2. `problem_set/Night_Watch_Rule_Language.pdf`
3. `problem_set/Night_Watch_Night_0.json` as a practice fixture, not a complete specification

If a detail is not defined by the official documents, do not silently invent it. Record the ambiguity and resolve it from the documents or ask the team.

## Implementation constraints

- Preserve official input files byte-for-byte.
- Do not add fraud checks or facts outside the published rule language.
- Keep parsing/compilation, fact resolution, feature computation, rule evaluation, bank mechanics, and event sequencing as separate modules.
- Use integer Taka and integer-safe calculations.
- Preserve JSON type distinctions; in particular, booleans are not numbers.
- Missing and null must remain distinguishable from empty strings.
- Never use `received_at` as the event ordering key.
- A duplicate with the same sequence and same payload replays the first stored response.
- A duplicate sequence with a different payload is a payload mismatch.
- Keep all state scoped to a session.
- Add tests for every bug fix and every rule-language edge case.

## Collaboration

- Use feature branches and pull requests.
- Do not have two agents edit the same files concurrently.
- Before changing behavior, add or update a focused test.
- Run `pytest` before requesting review.
- Do not commit `.env`, credentials, access tokens, local databases, virtual environments, or generated caches.
