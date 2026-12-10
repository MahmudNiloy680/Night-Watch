from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from night_watch.domain.models import (
    CustomerProfile,
    EventEnvelope,
    EventType,
    SessionConfig,
)


class PayloadModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Counterparty(PayloadModel):
    account_id: str = Field(strict=True, min_length=1)
    bank: str = Field(strict=True)
    name: str = Field(strict=True)
    first_seen: date | None


class Beneficiary(PayloadModel):
    account_id: str = Field(strict=True, min_length=1)
    bank: str = Field(strict=True)
    name: str = Field(strict=True)


class Merchant(PayloadModel):
    id: str = Field(strict=True)
    category: str = Field(strict=True)
    country: str = Field(strict=True)


class LoginPayload(PayloadModel):
    customer: CustomerProfile
    device_id: str = Field(strict=True)
    geo: str = Field(strict=True)
    success: bool = Field(strict=True)


class TransferPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    rail: Literal["NPSB", "BEFTN", "RTGS", "INTERNAL"]
    device_id: str = Field(strict=True)
    geo: str = Field(strict=True)
    counterparty: Counterparty
    memo: str | None = None


class MfsCashoutPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    agent_id: str = Field(strict=True)
    geo: str = Field(strict=True)
    memo: str | None = None


class CardTxnPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    card_id: str = Field(strict=True)
    merchant: Merchant
    entry_mode: Literal["ONLINE", "POS"]


class BillPayPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    biller_category: str = Field(strict=True)


class SalaryCreditPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    source: str = Field(strict=True)


class RemittanceInPayload(PayloadModel):
    customer: CustomerProfile
    account_id: str = Field(strict=True)
    amount: int = Field(strict=True, gt=0)
    source_country: str = Field(strict=True)


class DeviceChangePayload(PayloadModel):
    customer: CustomerProfile
    old_device_id: str = Field(strict=True)
    new_device_id: str = Field(strict=True)


class SimSwapPayload(PayloadModel):
    customer: CustomerProfile


class PasswordResetPayload(PayloadModel):
    customer: CustomerProfile
    device_id: str = Field(strict=True)
    method: str = Field(strict=True)


class BeneficiaryAddPayload(PayloadModel):
    customer: CustomerProfile
    beneficiary: Beneficiary


class AnalystVerdictPayload(PayloadModel):
    ref_seq: int = Field(strict=True, ge=1)
    verdict: Literal["FRAUD", "LEGIT"]


class RulesUpdatePayload(PayloadModel):
    rules: dict


class SessionStartPayload(PayloadModel):
    config: SessionConfig


class EmptyPayload(PayloadModel):
    pass


EVENT_PAYLOAD_MODELS = {
    EventType.ANALYST_VERDICT: AnalystVerdictPayload,
    EventType.BENEFICIARY_ADD: BeneficiaryAddPayload,
    EventType.BILL_PAY: BillPayPayload,
    EventType.CARD_TXN: CardTxnPayload,
    EventType.DEVICE_CHANGE: DeviceChangePayload,
    EventType.LOGIN: LoginPayload,
    EventType.MFS_CASHOUT: MfsCashoutPayload,
    EventType.PASSWORD_RESET: PasswordResetPayload,
    EventType.REMITTANCE_IN: RemittanceInPayload,
    EventType.RULES_UPDATE: RulesUpdatePayload,
    EventType.SALARY_CREDIT: SalaryCreditPayload,
    EventType.SESSION_END: EmptyPayload,
    EventType.SESSION_START: SessionStartPayload,
    EventType.SIM_SWAP: SimSwapPayload,
    EventType.TRANSFER: TransferPayload,
}


def validate_event(data: dict) -> tuple[EventEnvelope, BaseModel]:
    """Validate the common envelope, then the event-specific payload."""
    envelope = EventEnvelope.model_validate(data)
    payload_model = EVENT_PAYLOAD_MODELS[envelope.type]
    payload = payload_model.model_validate(data)
    return envelope, payload
