from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    FAMILY = "family"
    COORDINATOR = "coordinator"
    CAREGIVER = "caregiver"
    TRANSPORT_STAFF = "transport_staff"


class Language(StrEnum):
    EN = "en"
    GU = "gu"
    HI = "hi"


class AttendanceStatus(StrEnum):
    SCHEDULED = "scheduled"
    ATTENDED = "attended"
    ABSENT = "absent"
    CANCELLED = "cancelled"


class AssignmentStatus(StrEnum):
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TransportDirection(StrEnum):
    PICKUP = "pickup"
    DROPOFF = "dropoff"
    OUTING = "outing"


class BookingStatus(StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"


class MealType(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"


class ReservationStatus(StrEnum):
    RESERVED = "reserved"
    CANCELLED = "cancelled"


class ActivityCategory(StrEnum):
    RECREATION = "recreation"
    CULTURAL = "cultural"
    RELIGIOUS = "religious"
    OUTING = "outing"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class WorkflowStatus(StrEnum):
    PLANNING = "planning"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    REJECTED = "rejected"
    ESCALATED = "escalated"
    NEEDS_REVIEW = "needs_review"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class ExecutionStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    MODIFIED = "modified"
    ESCALATED = "escalated"
    STALE = "stale"


class AuditDecision(StrEnum):
    ALLOWED = "allowed"
    DENIED = "denied"
