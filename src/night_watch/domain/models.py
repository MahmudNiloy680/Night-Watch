import re
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EventType(StrEnum):
    ANALYST_VERDICT = "ANALYST_VERDICT"
    BENEFICIARY_ADD = "BENEFICIARY_ADD"
    BILL_PAY = "BILL_PAY"
    CARD_TXN = "CARD_TXN"
    DEVICE_CHANGE = "DEVICE_CHANGE"
    LOGIN = "LOGIN"
    MFS_CASHOUT = "MFS_CASHOUT"
    PASSWORD_RESET = "PASSWORD_RESET"
    REMITTANCE_IN = "REMITTANCE_IN"
    RULES_UPDATE = "RULES_UPDATE"
    SALARY_CREDIT = "SALARY_CREDIT"
    SESSION_END = "SESSION_END"
    SESSION_START = "SESSION_START"
    SIM_SWAP = "SIM_SWAP"
    TRANSFER = "TRANSFER"


_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$"
)


def validate_dhaka_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP_PATTERN.fullmatch(value):
        raise ValueError("timestamp must use YYYY-MM-DDTHH:MM:SS+06:00")

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid timestamp") from exc

    if parsed.utcoffset() != timedelta(hours=6):
        raise ValueError("timestamp must use Bangladesh time (+06:00)")

    return parsed


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EventEnvelope(DomainModel):
    session_id: str = Field(strict=True, min_length=1)
    seq: int = Field(strict=True, ge=1)
    type: EventType
    ts: datetime
    received_at: datetime

    @field_validator("ts", "received_at", mode="before")
    @classmethod
    def validate_timestamp(cls, value: Any) -> datetime:
        return validate_dhaka_timestamp(value)

    @model_validator(mode="after")
    def validate_received_at(self) -> "EventEnvelope":
        # Problem Statement Section 7.2: received_at is never earlier than
        # ts. It carries no order of its own, so it is never used to order
        # the events of a night.
        if self.received_at < self.ts:
            raise ValueError("received_at cannot precede ts")
        return self


class CustomerSegment(StrEnum):
    STUDENT = "STUDENT"
    SALARIED = "SALARIED"
    BUSINESS = "BUSINESS"
    ELDERLY = "ELDERLY"
    EXPAT_FAMILY = "EXPAT_FAMILY"
    GENERAL = "GENERAL"


class AgeBand(StrEnum):
    AGE_18_25 = "18-25"
    AGE_26_35 = "26-35"
    AGE_36_45 = "36-45"
    AGE_46_59 = "46-59"
    AGE_60_PLUS = "60+"
    

class CustomerProfile(DomainModel):
    id: str = Field(strict=True, min_length=1)
    segment: CustomerSegment
    age_band: AgeBand
    account_age_days: int = Field(strict=True, ge=0)
    last_active_days: int = Field(strict=True, ge=0)
    avg_monthly_out: int = Field(strict=True, ge=0)
    home_geo: str


class AccountConfig(DomainModel):
    account_id: str = Field(strict=True, min_length=1)
    customer_id: str = Field(strict=True, min_length=1)
    balance: int = Field(strict=True, ge=0)


class SessionConfig(DomainModel):
    night_start: datetime
    night_end: datetime
    hold_capacity_per_hour: int = Field(strict=True, ge=0)
    gap_timeout_ms: int = Field(strict=True, ge=1)
    accounts: list[AccountConfig] = Field(min_length=1)
    rules: dict[str, Any]

    @field_validator("night_start", "night_end", mode="before")
    @classmethod
    def validate_night_timestamp(cls, value: Any) -> datetime:
        return validate_dhaka_timestamp(value)

    @model_validator(mode="after")
    def validate_night_range(self) -> "SessionConfig":
        if self.night_end <= self.night_start:
            raise ValueError("night_end must be later than night_start")

        account_ids = [account.account_id for account in self.accounts]
        customer_ids = [account.customer_id for account in self.accounts]

        if len(account_ids) != len(set(account_ids)):
            raise ValueError("account_id values must be unique")

        if len(customer_ids) != len(set(customer_ids)):
            raise ValueError("each customer must own exactly one account")

        return self
