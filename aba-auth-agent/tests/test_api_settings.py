"""Caseload settings: defaults, saving, who sees what, and what is refused."""

import pytest

from data import store


@pytest.fixture
def signed_in(app):
    _sign_in(app, "tester", "pw-123")
    return app


def _sign_in(app, username, password):
    assert app.post("/api/auth/login", json={"username": username, "password": password}).status_code == 200


def test_settings_need_a_signed_in_user(app):
    assert app.get("/api/settings").status_code == 401
    assert app.put("/api/settings/practice", json={}).status_code == 401


def test_defaults_before_anything_is_saved(signed_in):
    body = signed_in.get("/api/settings").json()
    assert body["profile"] == {"name": "Test BCBA", "credential": "BCBA"}
    assert body["practice"]["pace_green_percent"] == 95
    assert body["practice"]["supervision_target_percent"] == 5
    assert [s["code"] for s in body["service_types"]] == ["97153", "97155", "97156", "97151"]


def test_profile_is_per_user_and_practice_settings_are_shared(signed_in):
    signed_in.put("/api/settings/profile", json={"name": " Dana Reyes ", "credential": "BCBA-D"})
    practice = {**signed_in.get("/api/settings").json()["practice"], "not_seen_days": 21, "custom_client_fields": ["School", " "]}
    assert signed_in.put("/api/settings/practice", json=practice).status_code == 200

    mine = signed_in.get("/api/settings").json()
    assert mine["profile"] == {"name": "Dana Reyes", "credential": "BCBA-D"}
    _sign_in(signed_in, "other", "pw-456")
    theirs = signed_in.get("/api/settings").json()
    assert theirs["profile"]["name"] == "Other BCBA"
    assert theirs["practice"]["not_seen_days"] == 21
    assert theirs["practice"]["custom_client_fields"] == ["School"]


@pytest.mark.parametrize(
    "change",
    [
        {"pace_green_percent": 80, "pace_yellow_percent": 90},
        {"pace_green_percent": 101},
        {"not_seen_days": 0},
        {"min_contacts_per_month": -1},
        {"custom_client_fields": ["School", "school"]},
    ],
)
def test_impossible_practice_settings_are_refused(signed_in, change):
    before = signed_in.get("/api/settings").json()["practice"]
    assert signed_in.put("/api/settings/practice", json={**before, **change}).status_code == 422
    assert signed_in.get("/api/settings").json()["practice"] == before


def test_removed_service_type_is_kept_and_can_come_back(signed_in):
    original = signed_in.get("/api/settings").json()["service_types"]
    signed_in.put("/api/settings/service-types", json=original)
    trimmed = [original[1], original[0]]
    assert signed_in.put("/api/settings/service-types", json=trimmed).json() == trimmed  # order is kept too

    with store.get_db() as conn:
        kept = conn.execute("SELECT label, is_active FROM service_types WHERE code = '97156'").fetchone()
    assert tuple(kept) == ("Parent / caregiver training", 0)

    restored = [*trimmed, {**original[2], "label": "Caregiver training"}]
    assert signed_in.put("/api/settings/service-types", json=restored).json() == restored


@pytest.mark.parametrize(
    "rows, reason",
    [
        ([], "Add at least one service type."),
        ([{"code": " "}], "Every service type needs a code."),
        ([{"code": "97153"}, {"code": "97153 "}], "The code 97153 is listed twice."),
    ],
)
def test_bad_service_type_lists_are_refused(signed_in, rows, reason):
    response = signed_in.put("/api/settings/service-types", json=rows)
    assert (response.status_code, response.json()["detail"]) == (422, reason)
    assert len(signed_in.get("/api/settings").json()["service_types"]) == 4
