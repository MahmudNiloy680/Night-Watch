# Architecture

## 1. Design goals

The service must produce deterministic, synchronous decisions while handling out-of-order delivery, duplicate requests, rule updates, stateful features, and concurrent requests.

The design prioritizes correctness and clear ownership of state over premature optimization.

## 2. High-level components

```mermaid
flowchart TD
    Client[Grader / HTTP client] --> API[FastAPI layer]
    API --> Validator[Envelope and payload validation]
    Validator --> Coordinator[Session coordinator]
    Coordinator --> Sequencer[Per-session sequence gate]
    Sequencer --> Processor[Event processor]
    Processor --> Compiler[Rule compiler]
    Processor --> Pipeline[Decision pipeline]
    Pipeline --> Facts[Fact resolver]
    Facts --> Features[Feature engine]
    Pipeline --> Evaluator[Rule evaluator]
    Processor --> Bank[Bank mechanics]
    Coordinator --> Store[Session state store]
    Store --> History[Processed event history]
    Store --> Ledger[Balances, holds, freezes]
    Store --> Rules[Active compiled ruleset]
    Store --> Replay[Sequence and response records]
```

## 3. Module responsibilities

### API (`api/`)

- Expose `GET /health` and `POST /decide`.
- Parse JSON and map validation/domain errors to the specified HTTP response.
- Keep HTTP concerns out of the rule engine and bank mechanics.

### Session coordinator and sequencing (`state/`)

- Own state by `session_id`.
- Serialize state transitions for a session.
- Buffer future sequence numbers while an earlier slot is outstanding.
- Apply the configured gap timeout and bounded wait behavior.
- Distinguish exact duplicates, payload mismatches, and stale sequence numbers.
- Commit sequence advancement, stored response, and event effects atomically from the perspective of concurrent requests.

Different sessions should be able to progress independently.

### Event processor (`domain/`)

- Route each valid event to the correct processing path.
- Apply the prescribed top-level pipeline in the official order.
- Decide which events enter rule evaluation and feature history.
- Keep event validation separate from rule-language compilation.

### Rule compiler (`engine/compiler.py`)

- Translate each rule's English `text` into the exact compiled structure.
- Use only the published keyword table and Section 1.7 conventions.
- Return a compilation failure when a rule cannot be translated faithfully.
- Do not infer conditions from rule IDs, reason codes, memos, or presumed intent.

### Fact resolver (`engine/facts.py`)

Resolve only:
1. `event.<path>` values from the current event;
2. the published built-in facts;
3. published `f.<feature>` values.

Unknown keywords are missing. Preserve strict JSON types and null/missing semantics.

### Feature engine (`engine/features.py`)

- Compute only features listed in the official keyword table.
- Use already processed, valid, non-duplicate history in sequence order.
- Respect each feature's key, event-type filter, amount filter, time window, and current-event inclusion rule.
- Use event timestamps for the inclusive `[t-W, t]` window.
- Keep history across `RULES_UPDATE` events within the same night.

### Rule evaluator (`engine/evaluator.py`)

- Evaluate `all`, `any`, `not`, and leaf conditions.
- Implement each operator's strict type and missing-value semantics exactly.
- Evaluate enabled rules by ascending priority, then rule ID in ascending code-point order.
- Stop only after a matching rule whose `stop` is true.
- Apply the ruleset default if no rule matches.

### Bank mechanics (`domain/bank.py`)

- Track spendable balances, reserved holds, credits, and frozen accounts.
- Apply money-in, money-out, hold-capacity, freeze, and internal-transfer behavior in the order specified by the problem statement.
- Ensure a hold reserves funds and does not behave like an approved debit.
- Ensure money-in events are credited even when the account is frozen.

## 4. State model

A session owns its own:

- immutable session configuration and account/customer mapping;
- current active compiled ruleset (or no active ruleset after failed initial compilation);
- processed event history;
- next sequence slot / gap state;
- per-sequence payload fingerprint and original response;
- account balances, reserved holds, and frozen flags;
- analyst verdict information and references to earlier events.

Do not share any of these across sessions.

A useful initial in-memory representation is:

```text
SessionState
  session_id
  config
  next_seq
  active_ruleset
  history[]
  sequence_records[seq] -> payload_digest + response
  accounts[account_id] -> AccountState
  analyst_verdicts
  lock
```

This is a conceptual model, not a mandated serialized schema.

## 5. Processing boundaries

Keep the following concepts distinct:

- **Received event:** arrived over HTTP.
- **Validated event:** passed request validation.
- **Sequenced event:** owns the current sequence turn.
- **Processed history event:** valid, non-duplicate event already processed and eligible for history.
- **Rule-evaluated event:** reached the rule engine.
- **Stored response:** canonical first response for a sequence, replayed for exact duplicates.

These distinctions are important for 400/409/422 behavior and feature history.

## 6. Concurrency strategy

Start with a per-session asynchronous lock and a single state transition function. Do not use one global lock for all sessions.

Within a session, the lock must cover the complete state transition: sequence decision, duplicate check, processing, bank effects, history update, and response storage. Avoid holding a lock while waiting for a missing sequence if that would prevent the missing event from entering; implement the sequence gate as a coordinator/condition mechanism rather than a naïve lock-and-sleep loop.

This is an implementation direction. Validate it against the exact sequencing requirements and stress tests before relying on it.

## 7. Persistence and deployment

Start with a clearly defined state-store interface and an in-memory implementation for local correctness tests. Before final deployment, choose a persistence strategy that survives the expected service lifecycle and concurrent requests. Do not assume process-local memory is sufficient if the deployment can restart or run multiple workers.

The final deployment must remain available for the evaluation window and expose the required HTTP contract.

## 8. Suggested implementation order

1. API shell and health endpoint.
2. Typed event models and validation/error mapping.
3. Session state and exact duplicate replay.
4. Sequence gate and gap behavior.
5. Rule AST and evaluator (operator semantics first).
6. Feature engine and fact resolver.
7. Rule-language compiler.
8. Bank mechanics and decision pipeline.
9. Analyst verdicts and internal transfers.
10. Concurrency, regression, load, and deployment tests.
