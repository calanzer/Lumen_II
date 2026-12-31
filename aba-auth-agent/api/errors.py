"""Error records that are safe to read outside the server.

An exception's message can quote a report ("could not parse 'Sam W...'"), so a record holds only
what comes from the code: the kind of error, the lines it passed through, and the action that was
running. Extra detail is added only for the kinds listed in `_detail`, which can't hold client data.
"""

import json
import sqlite3
import sys
import traceback
from typing import Optional

import anthropic
from pydantic import ValidationError

from pipeline.llm import LLMError

MARK = "LUMEN_ERROR "  # deploy/safe_errors.py looks for this
MAX_FRAMES = 12


def _kind(exc: BaseException) -> str:
    return f"{type(exc).__module__}.{type(exc).__name__}".removeprefix("builtins.")


def _detail(exc: BaseException) -> Optional[str]:
    if isinstance(exc, anthropic.APIStatusError):
        body = exc.body if isinstance(exc.body, dict) else {}
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        return f"HTTP {exc.status_code} {error.get('type', '')} request {exc.request_id}"
    if isinstance(exc, ValidationError):
        # Which model and rules, never the values or the field path (some keys come from the report)
        rules = sorted({e["type"] for e in exc.errors(include_input=False, include_context=False, include_url=False)})
        return f"{exc.title}: {', '.join(rules)}"
    if isinstance(exc, LLMError):
        return str(exc)  # fixed sentences written in pipeline/llm.py
    if isinstance(exc, sqlite3.OperationalError):
        return str(exc)  # about the database file or its tables; values are always passed separately
    if isinstance(exc, OSError) and exc.errno is not None:
        return f"errno {exc.errno}"  # the message can hold a filename
    return None


def safe_record(exc: BaseException, action: str) -> dict:
    frames = traceback.extract_tb(exc.__traceback__)[-MAX_FRAMES:]
    cause = exc.__cause__ or exc.__context__
    return {
        "action": action,
        "kind": _kind(exc),
        "detail": _detail(exc),
        "cause": _kind(cause) if cause else None,
        "at": [f"{'/'.join(f.filename.split('/')[-2:])}:{f.lineno} {f.name}" for f in frames],
    }


def record(exc: BaseException, action: str) -> None:
    """Write one line to the server's log. Never gets in the way of handling the error itself."""
    try:
        print(MARK + json.dumps(safe_record(exc, action)), file=sys.stderr, flush=True)
    except Exception:
        print(MARK + json.dumps({"action": action, "kind": _kind(exc)}), file=sys.stderr, flush=True)
