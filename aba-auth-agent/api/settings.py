"""Caseload settings: who the BCBA is, pacing and supervision thresholds, and billing codes.

The name and credential belong to the signed-in user. Everything else is shared by the practice,
like the client roster.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import require_user
from data import store

router = APIRouter(prefix="/api/settings", tags=["settings"])

PRACTICE = "practice"
Percent = Annotated[float, Field(ge=0, le=100)]
Days = Annotated[int, Field(ge=1, le=365)]
MonthlyCount = Annotated[int, Field(ge=0, le=31)]


class Profile(BaseModel):
    name: str = Field(default="", max_length=120)
    credential: str = Field(default="BCBA", max_length=60)


class PracticeSettings(BaseModel):
    """Supervision and pacing rules vary by credentialing body, insurer and employer, so each is a setting."""

    pace_green_percent: Percent = 95
    pace_yellow_percent: Percent = 85
    not_seen_days: Days = 14
    reassessment_lead_days: Days = 30
    supervision_target_percent: Percent = 5
    min_contacts_per_month: MonthlyCount = 2
    min_observations_per_month: MonthlyCount = 1
    week_starts_on: Literal["monday", "sunday"] = "monday"
    custom_client_fields: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=50)


class ServiceType(BaseModel):
    code: str = Field(max_length=20)
    label: str = Field(default="", max_length=120)
    minutes_per_unit: int = Field(default=15, ge=1, le=480)
    delivered_by: Literal["bcba", "technician", "either"] = "either"
    counts_as_direct: bool = False
    counts_as_supervision: bool = False


DEFAULT_SERVICE_TYPES = [
    ServiceType(code="97153", label="Direct therapy (technician)", delivered_by="technician", counts_as_direct=True),
    ServiceType(code="97155", label="Protocol modification (BCBA)", delivered_by="bcba", counts_as_supervision=True),
    ServiceType(code="97156", label="Parent / caregiver training", delivered_by="bcba"),
    ServiceType(code="97151", label="Assessment", delivered_by="bcba"),
]


def _user_scope(user: dict) -> str:
    return f"user:{user['username']}"


def _service_types() -> list[dict]:
    return store.list_service_types() or [s.model_dump() for s in DEFAULT_SERVICE_TYPES]


@router.get("")
def get_settings(user: dict = Depends(require_user)) -> dict:
    return {
        "profile": Profile(**{"name": user["name"], **store.get_settings(_user_scope(user))}).model_dump(),
        "practice": PracticeSettings(**store.get_settings(PRACTICE)).model_dump(),
        "service_types": _service_types(),
    }


@router.put("/profile")
def save_profile(body: Profile, user: dict = Depends(require_user)) -> dict:
    profile = {"name": body.name.strip(), "credential": body.credential.strip()}
    if not profile["name"]:
        raise HTTPException(422, "Enter your name.")
    store.save_settings(_user_scope(user), profile)
    return profile


@router.put("/practice")
def save_practice(body: PracticeSettings) -> dict:
    if body.pace_yellow_percent > body.pace_green_percent:
        raise HTTPException(422, "The yellow threshold must be at or below the green threshold.")
    fields = [name.strip() for name in body.custom_client_fields if name.strip()]
    if len({name.casefold() for name in fields}) != len(fields):
        raise HTTPException(422, "Each custom field needs a different name.")
    saved = {**body.model_dump(), "custom_client_fields": fields}
    store.save_settings(PRACTICE, saved)
    return saved


@router.put("/service-types")
def save_service_types(body: list[ServiceType]) -> list[dict]:
    rows = [{**s.model_dump(), "code": s.code.strip(), "label": s.label.strip()} for s in body]
    if not rows:
        raise HTTPException(422, "Add at least one service type.")
    codes = [row["code"] for row in rows]
    if not all(codes):
        raise HTTPException(422, "Every service type needs a code.")
    repeated = next((code for i, code in enumerate(codes) if code in codes[:i]), None)
    if repeated:
        raise HTTPException(422, f"The code {repeated} is listed twice.")
    store.replace_service_types(rows)
    return _service_types()
