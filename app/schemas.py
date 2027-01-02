from datetime import date
from decimal import Decimal
from enum import Enum

from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints


class Status(str, Enum):
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


def reject_nul(value: str) -> str:
    """Reject NUL (\x00) characters.

    SQLite stores a NUL inside text, but its string functions (including LIKE,
    which search uses) stop at the first NUL. A note such as "before\x00after"
    was stored and exported to CSV, yet "after" could never be found by search.
    """
    if "\x00" in value:
        raise ValueError("NUL characters (\x00) are not allowed")
    return value


def reject_control_chars(value: str) -> str:
    if any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value):
        raise ValueError("control characters are not allowed")
    return value


NoNul = AfterValidator(reject_nul)
NoControl = AfterValidator(reject_control_chars)

# Required text fields: surrounding whitespace is removed, and a value that is
# only whitespace or contains control characters is rejected.
RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoNul, NoControl
]

# Free-text fields (notes, phone, email). Notes allow newlines/tabs; phone trims & rejects blanks/control chars.
NotesText = Annotated[str, StringConstraints(max_length=2000), NoNul]
PhoneText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50), NoNul, NoControl
]
def reject_malformed_email(value: str) -> str:
    import re

    if any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value):
        raise ValueError("email must not contain control characters")
    if value.count("@") != 1:
        raise ValueError("email must contain exactly one @")
    local, _, domain = value.partition("@")
    if not local or len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("email local part is invalid")
    if not re.match(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$", local):
        raise ValueError("email local part contains invalid characters")
    if not domain or len(domain) > 253 or domain.startswith(".") or domain.endswith(".") or ".." in domain:
        raise ValueError("email domain is invalid")
    labels = domain.split(".")
    label_re = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
    if len(labels) < 2 or not all(label_re.match(label) for label in labels):
        raise ValueError("email domain labels are invalid")
    if not labels[-1].isalpha() or len(labels[-1]) < 2:
        raise ValueError("email top-level domain must be alphabetic and at least 2 characters")
    return value


EmailText = Annotated[
    str,
    StringConstraints(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    AfterValidator(reject_malformed_email),
    NoNul,
]


def reject_numeric_date(value):
    """Only accept ISO date strings (or date objects), not Unix timestamps.

    Pydantic also reads a number, or a string/bytes of digits, as a Unix timestamp
    in seconds. So "deadline": 1734566400 or b"1734566400" was silently stored as
    2024-12-19 instead of being rejected as a badly formatted date.
    """
    if isinstance(value, (int, float, Decimal)):  # includes bool
        raise ValueError("date must be an ISO date string (YYYY-MM-DD), not a number")
    if isinstance(value, (bytes, bytearray)):
        try:
            decoded = value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("date must be an ISO date string (YYYY-MM-DD)") from exc
        value = decoded
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return value
        raise ValueError("date must be an ISO date string (YYYY-MM-DD), not a number")
    return value


# Date fields: ISO date strings such as "2026-12-19" (a time part is allowed if
# it is midnight, and is dropped). Numeric Unix timestamps are rejected.
IsoDate = Annotated[date, BeforeValidator(reject_numeric_date)]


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


def reject_nul_url(value):
    from pydantic_core import Url

    if isinstance(value, Url):
        value = str(value)
    if isinstance(value, (bytes, bytearray)):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("URL must be valid UTF-8") from exc
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("NUL characters (\x00) are not allowed")
        if any(c.isspace() or ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value):
            raise ValueError("URLs must not contain whitespace or control characters")
        from urllib.parse import urlparse
        import ipaddress
        import re

        try:
            parsed = urlparse(value)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("URL has an invalid port") from exc
        if port is not None and not (1 <= port <= 65535):
            raise ValueError("URL port must be between 1 and 65535")
        if parsed.hostname:
            try:
                ipaddress.IPv4Address(parsed.hostname)
            except ValueError:
                stripped_host = parsed.hostname.rstrip(".")
                if not stripped_host:
                    raise ValueError("URL host must be a valid domain name or IP address")
                try:
                    ipaddress.IPv4Address(stripped_host)
                except ValueError:
                    if all(
                        re.match(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)\Z", part)
                        for part in stripped_host.split(".")
                    ):
                        raise ValueError("URL host must be a valid domain name or IP address")
                else:
                    raise ValueError("URL host must be a valid domain name or IP address")
    return value


SafeHttpUrl = Annotated[HttpUrl, BeforeValidator(reject_nul_url)]


class ApplicationCreate(BaseModel):
    company: RequiredText
    role: RequiredText
    link: SafeHttpUrl | None = None
    date_applied: IsoDate | None = None
    status: Status = Status.applied
    notes: NotesText | None = None
    deadline: IsoDate | None = Field(default=None, description="Application deadline (YYYY-MM-DD)")
    follow_up_date: IsoDate | None = Field(default=None, description="When to follow up (YYYY-MM-DD)")


class ApplicationUpdate(BaseModel):
    company: RequiredText | None = None
    role: RequiredText | None = None
    link: SafeHttpUrl | None = None
    date_applied: IsoDate | None = None
    status: Status | None = None
    notes: NotesText | None = None
    deadline: IsoDate | None = None
    follow_up_date: IsoDate | None = None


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


class StatusHistoryEvent(BaseModel):
    id: int
    application_id: int
    previous_status: Status | None
    status: Status
    changed_at: str = Field(description="UTC time when the status event was recorded")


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


class StatsOut(BaseModel):
    total: int
    by_status: dict[Status, int]
    open: int
    closed: int
    response_rate: float | None
    offer_rate: float | None
    first_date_applied: date | None
    last_date_applied: date | None
    overdue_reminders: int
    reminders_due_next_7_days: int


class ContactCreate(BaseModel):
    name: RequiredText
    email: EmailText | None = None
    phone: PhoneText | None = None
    linkedin: SafeHttpUrl | None = None
    notes: NotesText | None = None


class ContactUpdate(BaseModel):
    name: RequiredText | None = None
    email: EmailText | None = None
    phone: PhoneText | None = None
    linkedin: SafeHttpUrl | None = None
    notes: NotesText | None = None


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
