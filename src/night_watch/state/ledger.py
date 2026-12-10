from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Decision = Literal["APPROVE", "HOLD", "DECLINE"]
Verdict = Literal["FRAUD", "LEGIT"]


@dataclass
class AccountState:
    available_balance: int
    frozen: bool = False


@dataclass
class Hold:
    seq: int
    account_id: str
    amount: int
    event_type: str
    receiver_account_id: str | None = None


class BankLedger:
    def __init__(
        self,
        accounts: dict[str, int],
        hold_capacity_per_hour: int,
    ) -> None:
        self.accounts = {
            account_id: AccountState(balance)
            for account_id, balance in accounts.items()
        }
        self.hold_capacity_per_hour = hold_capacity_per_hour
        self.holds: dict[int, Hold] = {}
        self.resolved_holds: set[int] = set()
        self.hold_counts: dict[str, int] = {}
        self.fraudster_accounts: set[str] = set()
        self.event_types: dict[int, str] = {}

    def balance(self, account_id: str) -> int:
        return self.accounts[account_id].available_balance

    def is_frozen(self, account_id: str) -> bool:
        return self.accounts[account_id].frozen

    def is_confirmed_fraud(self, account_id: str) -> bool:
        return account_id in self.fraudster_accounts

    def credit(self, account_id: str, amount: int) -> int:
        """Credit incoming funds, even if the account is frozen."""
        self._validate_amount(amount)
        account = self.accounts[account_id]
        account.available_balance += amount
        return account.available_balance

    def process_money_out(
        self,
        *,
        seq: int,
        account_id: str,
        amount: int,
        event_type: str,
        timestamp: datetime,
        decision: Decision,
        reason_codes: list[str],
        matched_rules: list[str],
        freeze_on_decline: bool = False,
        receiver_account_id: str | None = None,
    ) -> dict:
        self._validate_amount(amount)
        account = self.accounts[account_id]

        self.event_types[seq] = event_type

        if account.frozen:
            decision = "DECLINE"
            reason_codes = ["ACCOUNT_FROZEN"]
        elif account.available_balance < amount:
            decision = "DECLINE"
            reason_codes = ["INSUFFICIENT_FUNDS"]

        hour_key = timestamp.strftime("%Y-%m-%dT%H")

        if decision == "HOLD":
            used = self.hold_counts.get(hour_key, 0)

            if used >= self.hold_capacity_per_hour:
                decision = "APPROVE"
                reason_codes = ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.hold_counts[hour_key] = used + 1

        if decision == "APPROVE":
            account.available_balance -= amount

            if receiver_account_id is not None:
                self.credit(receiver_account_id, amount)

        elif decision == "HOLD":
            account.available_balance -= amount
            self.holds[seq] = Hold(
                seq=seq,
                account_id=account_id,
                amount=amount,
                event_type=event_type,
                receiver_account_id=receiver_account_id,
            )

        elif decision == "DECLINE" and freeze_on_decline:
            account.frozen = True

        return {
            "decision": decision,
            "reason_codes": reason_codes,
            "matched_rules": matched_rules,
            "balance_after": account.available_balance,
        }

    def resolve_hold(
        self,
        seq: int,
        verdict: Verdict,
        *,
        payee_account_id: str | None = None,
    ) -> bool:
        """Resolve an open hold. Return False if no open hold exists.

        A FRAUD verdict on a TRANSFER marks the payee as a confirmed fraudster
        whatever the transfer was decided as, so the marking does not depend
        on an open hold (Problem Statement 10.4).
        """
        if (
            verdict == "FRAUD"
            and payee_account_id
            and self.event_types.get(seq) == "TRANSFER"
        ):
            self.fraudster_accounts.add(payee_account_id)

        hold = self.holds.pop(seq, None)

        if hold is None or seq in self.resolved_holds:
            return False

        self.resolved_holds.add(seq)

        if verdict == "FRAUD":
            self.credit(hold.account_id, hold.amount)

        elif verdict == "LEGIT" and hold.receiver_account_id is not None:
            self.credit(hold.receiver_account_id, hold.amount)

        return True

    @staticmethod
    def _validate_amount(amount: int) -> None:
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise ValueError("amount must be a positive integer")