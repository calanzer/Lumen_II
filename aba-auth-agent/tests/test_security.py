"""Accounts, two-step sign-in, sessions, roles, the activity log and production start-up checks."""

import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

import auth_config
import manage
from api import auth, totp
from data import store

GOOD_PASSWORD = "a much longer password"


def login(client, username="tester", password="pw-123"):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def code(client, value):
    return client.post("/api/auth/code", json={"code": value})


def code_for(secret, steps_ahead=0):
    return totp.code_at(secret, int(time.time() // totp.STEP_SECONDS) + steps_ahead)


def wrong_code(secret):
    good = {code_for(secret, n) for n in (-2, -1, 0, 1, 2)}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555") if c not in good)


def saved_user(username):
    return yaml.safe_load(auth_config.AUTH_CONFIG_PATH.read_text())["credentials"]["usernames"][username]


def set_user(username, **fields):
    with auth_config.edit_auth_config() as config:
        config["credentials"]["usernames"][username].update(fields)


def actions(username=None):
    return [row["action"] for row in store.list_activity(200, username=username)]


@pytest.fixture
def production(app, monkeypatch):
    """The same app run the way the server runs it, over https."""
    monkeypatch.setenv("ABA_PRODUCTION", "1")
    with auth_config.edit_auth_config() as config:
        config["cookie"]["key"] = "k" * 64
    from api.main import create_app

    with TestClient(create_app(), base_url="https://lumen.example") as client:
        yield client


class TestCodes:
    def test_matches_the_published_rfc_6238_vectors(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        for at, expected in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
            assert totp.code_at(secret, at // 30) == expected

    def test_allows_one_step_of_clock_drift_and_no_more(self):
        secret = totp.new_secret()
        now = 1_800_000_000
        step = now // 30
        assert [totp.matching_step(secret, totp.code_at(secret, step + n), now) for n in (-1, 0, 1)] == [step - 1, step, step + 1]
        assert totp.matching_step(secret, totp.code_at(secret, step + 3), now) is None
        for junk in ("", "abc", "１２３４５６"):
            assert totp.matching_step(secret, junk, now) is None


class TestTwoStepSignIn:
    def test_production_makes_a_new_user_link_a_phone_before_anything_opens(self, production):
        reply = login(production).json()
        assert reply["next"] == "link_phone" and reply["qr"].startswith("data:image/svg+xml")
        assert production.get("/api/auth/me").status_code == 401
        assert production.get("/api/clients").status_code == 401

        assert code(production, wrong_code(reply["secret"])).status_code == 401
        assert "totp_secret" not in saved_user("tester")
        assert code(production, code_for(reply["secret"])).json()["username"] == "tester"
        assert saved_user("tester")["totp_secret"] == reply["secret"]
        assert production.get("/api/clients").status_code == 200

    def test_a_linked_phone_is_asked_for_everywhere_not_only_in_production(self, app):
        set_user("tester", totp_secret=totp.new_secret())
        assert login(app).json() == {"next": "code"}  # and the secret isn't sent again
        assert app.get("/api/clients").status_code == 401

    def test_a_code_works_only_once(self, app):
        secret = totp.new_secret()
        set_user("tester", totp_secret=secret)
        used = code_for(secret)
        login(app)
        assert code(app, used).status_code == 200
        login(app)
        assert code(app, used).status_code == 401
        assert code(app, code_for(secret, 1)).status_code == 200

    def test_wrong_codes_lock_the_account_even_when_the_password_is_retyped(self, app):
        secret = totp.new_secret()
        set_user("tester", totp_secret=secret)
        for _ in range(5):
            assert login(app).status_code == 200
            assert code(app, wrong_code(secret)).status_code == 401
        assert login(app).status_code == 429
        assert code(app, code_for(secret)).status_code == 429

    def test_a_code_alone_or_after_the_wait_is_refused(self, app):
        secret = totp.new_secret()
        set_user("tester", totp_secret=secret)
        assert code(app, code_for(secret)).status_code == 401
        login(app)
        next(iter(auth._pending.values())).expires = time.time() - 1
        assert code(app, code_for(secret)).status_code == 401


class TestTemporaryPassword:
    def test_it_must_be_replaced_before_anything_opens(self, app, capsys):
        manage.main(["add-user", "jane", "--name", "Jane"])
        temporary = re.search(r"jane: (\S+)", capsys.readouterr().out)[1]
        assert login(app, "jane", temporary).json() == {"next": "password"}
        assert app.get("/api/clients").status_code == 401

        choose = lambda p: app.post("/api/auth/password", json={"password": p})  # noqa: E731
        assert choose("short").status_code == 422
        assert choose("x" * 73).status_code == 422
        assert choose(temporary).status_code == 422
        assert choose(GOOD_PASSWORD).json()["role"] == "clinician"
        app.post("/api/auth/logout")
        assert login(app, "jane", temporary).status_code == 401
        assert login(app, "jane", GOOD_PASSWORD).json()["name"] == "Jane"

    def test_a_linked_phone_is_needed_before_the_password_can_change(self, app):
        secret = totp.new_secret()
        set_user("tester", totp_secret=secret, must_change_password=True)
        assert login(app).json() == {"next": "code"}
        assert app.post("/api/auth/password", json={"password": GOOD_PASSWORD}).status_code == 409
        assert code(app, code_for(secret)).json() == {"next": "password"}
        assert app.post("/api/auth/password", json={"password": GOOD_PASSWORD}).json()["username"] == "tester"

    def test_the_password_route_is_closed_to_everyone_else(self, app):
        assert app.post("/api/auth/password", json={"password": GOOD_PASSWORD}).status_code == 401
        login(app)
        assert app.post("/api/auth/password", json={"password": GOOD_PASSWORD}).status_code == 401


class TestSessions:
    def test_signing_out_ends_the_session_for_a_copied_cookie_too(self, app):
        login(app)
        copy = dict(app.cookies)
        app.post("/api/auth/logout")
        app.cookies.update(copy)
        assert app.get("/api/clients").status_code == 401

    @pytest.mark.parametrize("command", [["remove-user"], ["reset-password"], ["reset-phone"]])
    def test_account_changes_end_that_users_sessions_only(self, app, command):
        other = TestClient(app.app)
        login(app)
        login(other, "other", "pw-456")
        manage.main([*command, "tester"])
        assert app.get("/api/clients").status_code == 401
        assert other.get("/api/clients").status_code == 200

    def test_it_runs_out_when_idle_and_after_the_longest_day(self, app):
        login(app)

        def age(column, seconds):
            with store.get_db() as conn:
                conn.execute(f"UPDATE sessions SET {column} = {column} - ?", (seconds,))

        age("last_seen", auth.IDLE_MINUTES * 60 - 30)
        assert app.get("/api/auth/me").status_code == 200  # which also restarts the clock
        age("last_seen", auth.IDLE_MINUTES * 60 + 1)
        assert app.get("/api/auth/me").status_code == 401
        login(app)
        age("created_at", auth.MAX_SESSION_HOURS * 3600 + 1)
        assert app.get("/api/auth/me").status_code == 401


class TestActivityLog:
    def test_viewing_and_changing_a_client_is_recorded_with_who_and_which(self, app):
        login(app)
        client = app.post("/api/clients", json={"display_name": "Private Name", "payor": "aetna"}).json()
        app.get(f"/api/clients/{client['id']}")
        app.post(f"/api/clients/{client['id']}/archive")
        entries = app.get("/api/audit").json()["entries"]
        assert [e["action"] for e in entries] == ["Archived a client", "Viewed a client", "Added a client", "Signed in"]
        assert all(e["username"] == "tester" and e["ip"] and e["ok"] for e in entries)
        assert [e["client_name"] for e in entries[:3]] == ["Private Name"] * 3

    def test_the_log_itself_holds_no_names_or_mistyped_passwords(self, app):
        login(app, username="my-secret-password")
        login(app)
        app.post("/api/clients", json={"display_name": "Private Name", "payor": "aetna"})
        with store.get_db() as conn:
            stored = str([tuple(r) for r in conn.execute("SELECT * FROM audit_log")])
        assert "Added a client" in stored and "Unknown username" in stored
        assert "Private Name" not in stored and "my-secret-password" not in stored

    def test_failed_sign_ins_and_refused_requests_are_recorded(self, app):
        login(app, password="wrong")
        login(app)
        app.get("/api/clients/no-such-client")
        app.post("/api/auth/logout")
        assert actions("tester") == ["Signed out", "Viewed a client", "Signed in", "Sign-in failed: wrong password"]
        assert [r["status"] for r in store.list_activity(10)] == [200, 404, 200, 401]

    def test_an_import_is_tied_to_the_client_it_landed_on(self, app):
        login(app)
        job = app.post("/api/imports", files={"file": ("r.docx", b"x")}).json()
        for _ in range(200):
            state = app.get(f"/api/imports/{job['id']}").json()
            if state["stage"] in ("done", "error"):
                break
            time.sleep(0.02)
        rows = store.list_activity(50)
        imported = next(r for r in rows if r["action"] == "Imported a report")
        assert imported["username"] == "tester" and imported["client_id"] == state["result"]["client_id"]
        assert [r["action"] for r in rows].count("Viewed an import") == 1  # polling isn't logged every time

    def test_nothing_is_shown_if_it_cannot_be_logged(self, app, monkeypatch):
        login(app)

        def broken(*_, **__):
            raise sqlite3.OperationalError("disk full")

        monkeypatch.setattr(store, "record_activity", broken)
        with pytest.raises(sqlite3.OperationalError):
            app.get("/api/clients")

    def test_entries_cannot_be_changed_or_deleted(self, app):
        login(app)
        for statement in ("UPDATE audit_log SET username = 'x'", "DELETE FROM audit_log"):
            with pytest.raises(sqlite3.IntegrityError), store.get_db() as conn:
                conn.execute(statement)

    def test_only_an_administrator_can_read_it(self, app):
        assert app.get("/api/audit").status_code == 401
        login(app, "other", "pw-456")
        assert app.get("/api/audit").status_code == 403
        manage.main(["set-role", "other", "admin"])
        assert app.get("/api/audit").status_code == 200

    def test_pages_and_filters(self, app):
        login(app, "other", "pw-456")
        login(app)
        for _ in range(3):
            app.get("/api/clients")
        first = app.get("/api/audit?limit=2").json()
        assert first["more"] and first["usernames"] == ["other", "tester"]
        older = app.get(f"/api/audit?limit=200&before={first['entries'][-1]['id']}").json()
        assert not older["more"] and older["entries"][0]["id"] < first["entries"][-1]["id"]
        assert {e["username"] for e in app.get("/api/audit?username=other").json()["entries"]} == {"other"}


class TestConfigFile:
    @pytest.fixture
    def fresh(self, monkeypatch, tmp_path):
        monkeypatch.setattr(auth_config, "AUTH_CONFIG_PATH", tmp_path / "config" / "auth.yaml")
        return auth_config.AUTH_CONFIG_PATH

    def test_a_fresh_one_has_no_users_a_random_key_and_is_private(self, fresh):
        config = auth_config.load_auth_config()
        assert config["credentials"]["usernames"] == {} and len(config["cookie"]["key"]) == 64
        assert auth_config.load_auth_config() == config  # stays the same afterwards
        assert fresh.stat().st_mode & 0o077 == 0

    def test_the_old_published_key_is_replaced_and_users_are_kept(self, fresh):
        fresh.parent.mkdir()
        users = {"jane": {"name": "Jane", "password": "x"}}
        fresh.write_text(yaml.dump({"credentials": {"usernames": users}, "cookie": {"key": "aba_auth_agent_signature_key"}}))
        config = auth_config.load_auth_config()
        assert len(config["cookie"]["key"]) == 64 and config["credentials"]["usernames"] == users


class TestProductionStart:
    def test_refuses_shortcuts_short_keys_and_the_old_default_password(self, app, monkeypatch):
        from api.main import create_app

        monkeypatch.setenv("ABA_PRODUCTION", "1")
        with pytest.raises(auth_config.UnsafeConfig, match="signing key"):
            create_app()
        with auth_config.edit_auth_config() as config:
            config["cookie"]["key"] = "k" * 64
        create_app()
        set_user("tester", password=auth_config.hash_password("changeme"))
        with pytest.raises(auth_config.UnsafeConfig, match="reset-password tester"):
            create_app()
        monkeypatch.setenv("ABA_LOCAL_NO_LOGIN", "1")
        with pytest.raises(auth_config.UnsafeConfig, match="ABA_LOCAL_NO_LOGIN"):
            create_app()

    def test_cookie_headers_and_docs(self, production):
        reply = login(production)
        assert "secure" in reply.headers["set-cookie"].lower() and "httponly" in reply.headers["set-cookie"].lower()
        assert reply.headers["cache-control"] == "no-store" and reply.headers["x-frame-options"] == "DENY"
        assert "strict-transport-security" in reply.headers
        assert '"paths"' not in production.get("/openapi.json").text


class TestRemoteUserCommand:
    """deploy/users.sh runs for whoever sends the command, so it must never show them a password."""

    def test_a_temporary_password_is_stored_and_not_printed(self, tmp_path):
        root = Path(__file__).parent.parent
        aws, users = tmp_path / "aws", tmp_path / "lumen-users"
        aws.write_text(f'#!/bin/bash\nfor a; do [[ $a == file://* ]] && cp "${{a#file://}}" {tmp_path}/stored; done; true\n')
        users.write_text(f'#!/bin/bash\nexec {sys.executable} {root}/manage.py "$@"\n')
        for script in (aws, users):
            script.chmod(0o755)
        (tmp_path / "aws.env").write_text("AWS_DEFAULT_REGION=us-west-2\n")
        env = {
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "LUMEN_USERS": str(users),
            "LUMEN_AWS_ENV": str(tmp_path / "aws.env"),
            "ABA_AUTH_CONFIG": str(tmp_path / "auth.yaml"),
            "ABA_DB_PATH": str(tmp_path / "users.db"),
        }
        command = [str(root / "deploy" / "users.sh"), "add-user", "jane", "Jane Doe", "admin"]
        done = subprocess.run(command, env=env, capture_output=True, text=True)

        password = (tmp_path / "stored").read_text()
        saved = yaml.safe_load((tmp_path / "auth.yaml").read_text())["credentials"]["usernames"]["jane"]
        assert done.returncode == 0 and auth_config.password_matches(password, saved["password"])
        assert saved["name"] == "Jane Doe" and saved["role"] == "admin"
        assert password not in done.stdout + done.stderr
