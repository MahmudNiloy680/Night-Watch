# API contract

This document is an implementation checklist. The official Problem Statement remains authoritative.

## Endpoints

### `GET /health`

- Success: HTTP `200`
- Body:

```json
{"status":"ok"}
```

### `POST /decide`

Accepts one event JSON object and returns one synchronous JSON response.

## Request envelope

| Field | Type | Meaning |
|---|---|---|
| `session_id` | string | Simulated night identifier |
| `seq` | integer | Event identity and authoritative order |
| `type` | string | Defined event type |
| `ts` | timestamp | Event time |
| `received_at` | timestamp | Delivery time; not an ordering key |

Timestamps use whole seconds and Bangladesh `+06:00` offset.

## Event types

| Type | Required payload |
|---|---|
| `SESSION_START` | `config` |
| `SESSION_END` | none |
| `RULES_UPDATE` | `rules` |
| `LOGIN` | `customer`, `device_id`, `geo`, `success` |
| `DEVICE_CHANGE` | `customer`, `old_device_id`, `new_device_id` |
| `SIM_SWAP` | `customer` |
| `PASSWORD_RESET` | `customer`, `device_id`, `method` |
| `BENEFICIARY_ADD` | `customer`, `beneficiary` |
| `TRANSFER` | `customer`, `account_id`, `amount`, `rail`, `device_id`, `geo`, `counterparty`; optional `memo` |
| `MFS_CASHOUT` | `customer`, `account_id`, `amount`, `agent_id`, `geo`; optional `memo` |
| `CARD_TXN` | `customer`, `account_id`, `amount`, `card_id`, `merchant`, `entry_mode` |
| `BILL_PAY` | `customer`, `account_id`, `amount`, `biller_category` |
| `SALARY_CREDIT` | `customer`, `account_id`, `amount`, `source` |
| `REMITTANCE_IN` | `customer`, `account_id`, `amount`, `source_country` |
| `ANALYST_VERDICT` | `ref_seq`, `verdict` |

## Response shape

The exact response schema and event-specific ACK/decision fields must be implemented from the official Problem Statement. Do not use this document as a substitute for that schema.

Response behavior to preserve:

- Money-out events: `APPROVE`, `HOLD`, or `DECLINE`.
- Money-in events: `APPROVE`.
- Non-money events: plain `ACK`.
- Include the required reason codes, matched rules, actions, balance, facts, and explanation fields where specified.
- `facts` contains only built-in facts/features read by enabled rules; missing values are `null`. Do not echo `event.*` fields.

## Error mapping

| HTTP | Error |
|---|---|
| 400 | `MALFORMED_JSON` |
| 400 | `MISSING_FIELD` |
| 400 | `INVALID_FIELD` |
| 400 | `UNKNOWN_TYPE` |
| 400 | `UNKNOWN_SESSION` |
| 400 | `UNKNOWN_ACCOUNT` |
| 409 | `PAYLOAD_MISMATCH` |
| 409 | `STALE_SEQ` |
| 422 | `COMPILATION_FAILED` |

State semantics:

- A 400 changes no state, is not stored, and does not consume the sequence slot.
- A 422 consumes the sequence slot; an exact duplicate replays the same 422.
- A failed initial ruleset compilation leaves the night initialized with config/accounts but without active rules; rule-engine events use the ruleset default.
- A failed `RULES_UPDATE` leaves the previous ruleset active.
- An exact duplicate returns the first stored response, even if the active ruleset has since changed.

## Validation checklist

- Positive whole-Taka integer amounts.
- Strict booleans; booleans must not pass numeric checks.
- Exact enum values.
- Required fields and nullability.
- Customer/account references.
- Timestamp format and ordering constraints.
- `counterparty.first_seen` date or null.
- `INTERNAL` recipient account must exist in the same night.
