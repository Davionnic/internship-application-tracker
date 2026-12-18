from datetime import date
from enum import Enum

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints


class Status(str, Enum):
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


# Required text fields: surrounding whitespace is removed, and a value that is
# only whitespace is rejected instead of being stored as a blank name.
RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SortField(str, Enum):
    id = "id"
    company = "company"
    role = "role"
    status = "status"
    date_applied = "date_applied"
    deadline = "deadline"
    follow_up_date = "follow_up_date"
    updated_at = "updated_at"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


# Applications in these statuses no longer need deadline or follow-up reminders.
CLOSED_STATUSES = frozenset({Status.offer, Status.rejected, Status.withdrawn})


class ApplicationCreate(BaseModel):
    company: RequiredText
    role: RequiredText
    link: HttpUrl | None = None
    date_applied: date | None = None
    status: Status = Status.applied
    notes: str | None = Field(default=None, max_length=2000)
    deadline: date | None = Field(default=None, description="Application deadline (YYYY-MM-DD)")
    follow_up_date: date | None = Field(default=None, description="When to follow up (YYYY-MM-DD)")


class ApplicationUpdate(BaseModel):
    company: RequiredText | None = None
    role: RequiredText | None = None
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
    name: RequiredText
    email: str | None = Field(default=None, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=50)
    linkedin: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=2000)


class ContactUpdate(BaseModel):
    name: RequiredText | None = None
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
