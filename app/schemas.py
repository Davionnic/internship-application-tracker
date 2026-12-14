from datetime import date
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Status(str, Enum):
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


# Applications in these statuses no longer need deadline or follow-up reminders.
CLOSED_STATUSES = frozenset({Status.offer, Status.rejected, Status.withdrawn})


class ApplicationCreate(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    link: HttpUrl | None = None
    date_applied: date | None = None
    status: Status = Status.applied
    notes: str | None = Field(default=None, max_length=2000)
    deadline: date | None = Field(default=None, description="Application deadline (YYYY-MM-DD)")
    follow_up_date: date | None = Field(default=None, description="When to follow up (YYYY-MM-DD)")


class ApplicationUpdate(BaseModel):
    company: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = Field(default=None, min_length=1, max_length=200)
    link: HttpUrl | None = None
    date_applied: date | None = None
    status: Status | None = None
    notes: str | None = Field(default=None, max_length=2000)
    deadline: date | None = None
    follow_up_date: date | None = None


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: str
    role: str
    link: str | None
    date_applied: date | None
    status: Status
    notes: str | None
    deadline: date | None
    follow_up_date: date | None
    created_at: str
    updated_at: str


class DueKind(str, Enum):
    deadline = "deadline"
    follow_up = "follow_up"


class DueItem(BaseModel):
    application_id: int
    company: str
    role: str
    status: Status
    kind: DueKind
    date: date
    days_left: int = Field(description="Days until the date; negative means overdue")


class DueOut(BaseModel):
    today: date
    days: int
    overdue: list[DueItem]
    due_soon: list[DueItem]


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=50)
    linkedin: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=2000)


class ContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=50)
    linkedin: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=2000)


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    name: str
    email: str | None
    phone: str | None
    linkedin: str | None
    notes: str | None
    created_at: str
    updated_at: str
