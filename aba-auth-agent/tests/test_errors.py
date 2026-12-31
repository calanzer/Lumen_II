"""Errors can be read outside the server, so nothing from a report may reach them."""

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import anthropic
import httpx
import pytest
from pydantic import BaseModel

from api import errors
from pipeline.llm import LLMError

SAFE = Path(__file__).parent.parent / "deploy" / "safe_errors.py"
SECRET = "Sam Whitfield"


def caught(run):
    try:
        run()
    except Exception as exc:
        return exc
    raise AssertionError("nothing was raised")


def boom():
    raise ValueError(f"could not read {SECRET}")


def read_back(*messages):
    """What lumen-errors prints for these log lines."""
    journal = "\n".join(json.dumps({"MESSAGE": m, "__REALTIME_TIMESTAMP": "1800000000000000"}) for m in messages)
    return subprocess.run([sys.executable, "-I", str(SAFE)], input=journal, capture_output=True, text=True, check=True).stdout


class TestRecords:
    def test_it_says_what_and_where_but_not_the_message(self):
        def wrapped():
            try:
                boom()
            except ValueError as exc:
                raise RuntimeError(f"import of {SECRET} failed") from exc

        found = errors.safe_record(caught(wrapped), "import: read")
        assert found["kind"] == "RuntimeError" and found["cause"] == "ValueError"
        assert found["action"] == "import: read" and "test_errors.py" in found["at"][-1] and "wrapped" in found["at"][-1]
        assert SECRET not in json.dumps(found)

    def test_a_validation_error_names_the_rule_but_not_the_value_or_key(self):
        class Scores(BaseModel):
            by_domain: dict[str, int]

        found = errors.safe_record(caught(lambda: Scores(by_domain={SECRET: "Whitfield"})), "x")
        assert found["detail"] == "Scores: int_parsing"

    def test_a_file_error_does_not_name_the_file(self):
        found = errors.safe_record(caught(lambda: open(f"/nowhere/{SECRET}.pdf")), "x")
        assert found["detail"] == "errno 2"

    def test_a_claude_api_error_keeps_what_support_needs(self):
        response = httpx.Response(
            400, headers={"request-id": "req_1"}, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        )
        body = {"error": {"type": "invalid_request_error", "message": f"bad text: {SECRET}"}}
        exc = anthropic.BadRequestError(f"400 {SECRET}", response=response, body=body)
        assert errors.safe_record(exc, "x")["detail"] == "HTTP 400 invalid_request_error request req_1"

    def test_details_that_cannot_hold_client_data_are_kept(self):
        assert errors.safe_record(sqlite3.OperationalError("disk I/O error"), "x")["detail"] == "disk I/O error"
        assert errors.safe_record(LLMError("The AI returned an empty response."), "x")["detail"].startswith("The AI")


class TestReadingThemBack:
    def test_records_and_tracebacks_are_shown_and_all_else_is_dropped(self):
        record = errors.MARK + json.dumps({**errors.safe_record(caught(boom), "export"), "extra": SECRET})
        shown = read_back(
            f"INFO: opened {SECRET}",
            record,
            record,
            errors.MARK + "not json " + SECRET,
            "Traceback (most recent call last):",
            '  File "/opt/lumen/aba-auth-agent/api/main.py", line 12, in create_app',
            f'    raise ValueError("{SECRET}")',
            f"ValueError: {SECRET}",
            f"{SECRET}Error: not an error line",
            f'  File "/home/{SECRET}/x.py", line 3, in y',
        )
        assert SECRET not in shown and "Whitfield" not in shown
        assert "action: export" in shown and "(2 times" in shown
        assert "kind: ValueError" in shown and "api/main.py:12 create_app" in shown

    def test_a_missing_package_is_named(self):
        shown = read_back('  File "/opt/lumen/aba-auth-agent/api/auth.py", line 14, in <module>', "ModuleNotFoundError: No module named 'segno'")
        assert "No module named 'segno'" in shown and "api/auth.py:14 <module>" in shown

    def test_a_quiet_log_says_so(self):
        assert read_back("INFO: started") == "No errors recorded.\n"


class TestTheAppRecordsThem:
    def login(self, app):
        app.post("/api/auth/login", json={"username": "tester", "password": "pw-123"})

    def recorded(self, capsys):
        lines = [x for x in capsys.readouterr().err.splitlines() if x.startswith(errors.MARK)]
        assert not any(SECRET in line for line in lines)
        return [json.loads(line.removeprefix(errors.MARK)) for line in lines]

    @pytest.mark.parametrize("step, action", [("fail_extract", "import: read"), ("fail_draft", "import: draft"), ("fail_check", "import: check")])
    def test_a_failed_import_step(self, app, capsys, step, action):
        self.login(app)
        app.state[step] = f"trouble with {SECRET}"
        job = app.post("/api/imports", files={"file": (f"{SECRET}.docx", b"x")}).json()
        for _ in range(200):
            if app.get(f"/api/imports/{job['id']}").json()["stage"] in ("done", "error"):
                break
            time.sleep(0.02)
        assert [r["action"] for r in self.recorded(capsys)] == [action]

    def test_an_unexpected_error_in_any_route(self, app, capsys, monkeypatch):
        self.login(app)
        monkeypatch.setattr("data.store.get_client", lambda _: boom())
        with pytest.raises(ValueError):
            app.get(f"/api/clients/{SECRET}")
        (found,) = self.recorded(capsys)
        assert found["action"] == "GET /api/clients/{client_id}" and found["kind"] == "ValueError"
