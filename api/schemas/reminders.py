from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ReminderSourceType = Literal["routine", "task"]

REMINDER_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d(:00)?$"


def normalize_reminder_time(value: str) -> str:
    """Validate a 24-hour ``HH:MM`` value."""
    raw = (value or "").strip()
    match = None
    if len(raw) == 5 and raw[2] == ":":
        match = raw
    elif len(raw) == 8 and raw[5] == ":":
        # Accept ``HH:MM:SS`` from a native time input.
        match = raw[:5] if raw[5:] == ":00" else None
    if match is None:
        raise ValueError("알림 시각은 24시간제 HH:MM 형식으로 입력해주세요.")
    hour = int(match[:2])
    minute = int(match[3:])
    if hour > 23 or minute > 59:
        raise ValueError("알림 시각이 올바르지 않습니다.")
    return f"{hour:02d}:{minute:02d}"


class ReminderCreate(BaseModel):
    source_type: ReminderSourceType
    source_id: int = Field(ge=1)
    # Task alarms may target one date. ``None`` repeats on every active day.
    reminder_date: date | None = None
    time_of_day: str = Field(pattern=REMINDER_TIME_PATTERN)
    enabled: bool = True

    @field_validator("time_of_day")
    @classmethod
    def validate_time_of_day(cls, value: str) -> str:
        return normalize_reminder_time(value)


class ReminderUpdate(BaseModel):
    reminder_date: date | None = None
    time_of_day: str | None = Field(
        default=None,
        pattern=REMINDER_TIME_PATTERN,
    )
    enabled: bool | None = None

    @field_validator("time_of_day")
    @classmethod
    def validate_time_of_day(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_reminder_time(value)


class ReminderRead(BaseModel):
    id: int
    source_type: ReminderSourceType
    source_id: int
    reminder_date: date | None = None
    time_of_day: str
    enabled: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RemindersResponse(BaseModel):
    timezone: str = "Asia/Seoul"
    step_minutes: int = 1
    max_count: int = 10
    reminders: list[ReminderRead] = Field(default_factory=list)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushKeys
    user_agent: str | None = Field(default=None, max_length=512)


class PushSubscriptionDelete(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)


class PushPublicKeyRead(BaseModel):
    enabled: bool
    public_key: str | None = None


class PushTestResult(BaseModel):
    total: int
    sent: int
    failed: int
    message: str | None = None
