import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import (
    ActivityCategory,
    AssignmentStatus,
    AttendanceStatus,
    BookingStatus,
    Language,
    MealType,
    ReservationStatus,
    TransportDirection,
)


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ResidentSummary(_ORM):
    id: uuid.UUID
    first_name: str
    last_name: str
    preferred_language: Language
    service_area: str
    uses_wheelchair: bool
    is_active: bool


class FamilyContact(BaseModel):
    user_id: uuid.UUID
    full_name: str
    relationship_label: str
    is_primary_contact: bool


class MealPreferenceOut(_ORM):
    diet_tags: list[str]
    allergy_restrictions: list[str]
    notes: str | None
    documented_at: datetime


class ResidentDetail(ResidentSummary):
    date_of_birth: date
    mobility_notes: str | None
    meal_preferences: MealPreferenceOut | None
    family_contacts: list[FamilyContact]


class AttendanceOut(_ORM):
    id: uuid.UUID
    service_date: date
    status: AttendanceStatus
    reason: str | None


class TransportBookingOut(BaseModel):
    id: uuid.UUID
    service_date: date
    direction: TransportDirection
    status: BookingStatus
    departs_at: datetime
    vehicle_name: str
    pickup_address_label: str


class MealReservationOut(BaseModel):
    id: uuid.UUID
    service_date: date
    meal_type: MealType
    status: ReservationStatus
    meal_name: str
    diet_tags: list[str]


class ActivityReservationOut(BaseModel):
    id: uuid.UUID
    activity_id: uuid.UUID
    title: str
    category: ActivityCategory
    starts_at: datetime
    status: ReservationStatus


class CaregiverVisitOut(BaseModel):
    id: uuid.UUID
    caregiver_name: str
    starts_at: datetime
    ends_at: datetime
    service_type: str
    status: AssignmentStatus


class ResidentSchedule(BaseModel):
    resident_id: uuid.UUID
    from_date: date
    to_date: date
    attendance: list[AttendanceOut]
    transport: list[TransportBookingOut]
    meals: list[MealReservationOut]
    activities: list[ActivityReservationOut]
    caregiver_visits: list[CaregiverVisitOut]
