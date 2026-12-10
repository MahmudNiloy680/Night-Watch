"""Per-session state.

Each session owns its own night: the immutable configuration, the accounts,
the active compiled ruleset, the processed event history, the ledger, and the
analyst verdict bookkeeping. Nothing is shared between sessions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from night_watch.engine.history import FeatureHistory
from night_watch.state.ledger import BankLedger


@dataclass
class SessionState:
    """Everything one night owns."""

    session_id: str

    config: Any = None

    #: The compiled ruleset in force, or None when the night has no rules.
    active_ruleset: dict[str, Any] | None = None

    #: The history of the events that reached the rule engine.
    history: FeatureHistory = field(default_factory=FeatureHistory)

    #: The balances, holds and freezes of the night's accounts.
    ledger: BankLedger | None = None

    #: The accounts of the night, by account id.
    accounts: dict[str, str] = field(default_factory=dict)

    #: The decisions of the night, by sequence number.
    decisions: dict[int, dict[str, Any]] = field(default_factory=dict)

    #: The payee of each transfer, by the transfer's sequence number.
    payees: dict[int, str] = field(default_factory=dict)

    #: The customer of each account.
    customers: dict[str, str] = field(default_factory=dict)

    #: The event time of the last processed event, and the seq it had.
    #:
    #: Problem Statement Section 7.2: ``ts`` is strictly increasing with
    #: seq, so a higher seq always happened later. The last event time is
    #: kept as one pair, because a sequence number may be missing for good:
    #: when a gap is given up, the night moves past the missing seq and the
    #: event that follows it is still later than the one before the gap.
    last_event: tuple[int, Any] | None = None

    def __post_init__(self) -> None:
        if self.ledger is None and self.config is not None:
            self._build_ledger()

    def _build_ledger(self) -> None:
        """Create the ledger from the session configuration."""
        accounts = {
            account.account_id: account.balance
            for account in self.config.accounts
        }

        self.ledger = BankLedger(
            accounts,
            self.config.hold_capacity_per_hour,
        )

        self.accounts = {
            account.account_id: account.customer_id
            for account in self.config.accounts
        }

        self.customers = {
            account.customer_id: account.account_id
            for account in self.config.accounts
        }

    def is_known_account(self, account_id: str) -> bool:
        """True when the account belongs to this night."""
        return account_id in self.accounts
