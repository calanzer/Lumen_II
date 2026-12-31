"""The activity log: one entry for every request that reads or changes data.

Written before the answer is sent, so if the log can't be written nothing is shown. Entries
hold who, when, from where, what kind of action, and record ids. Never names, notes or report
contents, and never query strings.
"""

import time
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from api import errors
from api.auth import require_admin
from data import store

router = APIRouter(prefix="/api/audit", tags=["audit"])

ACTIONS = {
    ("GET", "/api/clients"): "Viewed the client list",
    ("POST", "/api/clients"): "Added a client",
    ("GET", "/api/clients/{client_id}"): "Viewed a client",
    ("POST", "/api/clients/{client_id}/periods"): "Added an authorization period",
    ("POST", "/api/clients/{client_id}/archive"): "Archived a client",
    ("GET", "/api/periods/{period_id}"): "Viewed an authorization",
    ("PATCH", "/api/periods/{period_id}"): "Edited notes",
    ("PUT", "/api/periods/{period_id}/data"): "Edited clinical data",
    ("PUT", "/api/periods/{period_id}/narrative"): "Edited a narrative",
    ("POST", "/api/periods/{period_id}/generate"): "Generated a narrative",
    ("GET", "/api/periods/{period_id}/generate"): "Viewed narrative progress",
    ("POST", "/api/periods/{period_id}/export"): "Exported a report",
    ("POST", "/api/periods/{period_id}/submitted"): "Marked a report submitted",
    ("POST", "/api/imports"): "Uploaded a report",
    ("GET", "/api/imports/{job_id}"): "Viewed an import",
    ("POST", "/api/imports/{job_id}/answers"): "Answered import questions",
    ("POST", "/api/templates/analyze"): "Analyzed a past report",
    ("PUT", "/api/templates/{payor}"): "Saved a template",
    ("DELETE", "/api/templates/{payor}"): "Reset a template",
    ("PUT", "/api/settings/profile"): "Edited their profile",
    ("PUT", "/api/settings/practice"): "Edited practice settings",
    ("PUT", "/api/settings/service-types"): "Edited billing codes",
    ("GET", "/api/audit"): "Viewed the activity log",
}

# No client information behind these
NOT_LOGGED = {("GET", "/api/payors"), ("GET", "/api/settings"), ("GET", "/api/templates/{payor}")}

# The screens ask for these every second or two while work runs, so repeats are logged once a minute
POLLED = {("GET", "/api/periods/{period_id}/generate"), ("GET", "/api/imports/{job_id}")}
POLL_SECONDS = 60
_last_poll: dict[tuple, float] = {}


def _is_repeat_poll(key: tuple, username: str, path: str, status: int) -> bool:
    if key not in POLLED:
        return False
    now = time.time()
    for old in [k for k, at in list(_last_poll.items()) if at < now - POLL_SECONDS]:
        _last_poll.pop(old, None)
    poll = (username, path, status)
    if poll in _last_poll:
        return True
    _last_poll[poll] = now
    return False


def _record(request: Request, status: int) -> None:
    username: Optional[str] = getattr(request.state, "username", None)
    route = getattr(request.scope.get("route"), "path", None)
    # Sign-in and sign-out write their own entries. No username means nothing was let through.
    if username is None or route is None or route.startswith("/api/auth/"):
        return
    key = (request.method, route)
    if key in NOT_LOGGED or _is_repeat_poll(key, username, request.url.path, status):
        return
    params = request.path_params
    store.record_activity(
        ACTIONS.get(key, f"{request.method} {route}"),
        username,
        request.client.host if request.client else None,
        status,
        client_id=params.get("client_id") or getattr(request.state, "client_id", None),
        period_id=params.get("period_id"),
        detail=params.get("payor"),
    )


async def log_activity(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    request.state.username = None  # made here so the route's dependencies share this state
    try:
        response = await call_next(request)
    except Exception as exc:
        route = getattr(request.scope.get("route"), "path", "unknown route")
        errors.record(exc, f"{request.method} {route}")
        await run_in_threadpool(_record, request, 500)
        raise
    await run_in_threadpool(_record, request, response.status_code)
    response.headers["Cache-Control"] = "no-store"  # keep client data out of browser caches
    return response


MAX_PAGE = 200


@router.get("")
def activity(
    before: Optional[int] = None,
    username: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=MAX_PAGE),
    _: dict = Depends(require_admin),
) -> dict:
    rows = store.list_activity(limit + 1, before, username)
    return {
        "entries": [
            {
                "id": r["id"],
                "at": r["at"] + "Z",  # stored in UTC
                "username": r["username"],
                "ip": r["ip"],
                "action": r["action"],
                "ok": r["status"] is None or r["status"] < 400,
                "client_id": r["known_client_id"],
                "client_name": r["client_name"],
                "detail": r["detail"],
            }
            for r in rows[:limit]
        ],
        "more": len(rows) > limit,
        "usernames": store.activity_usernames(),
    }
