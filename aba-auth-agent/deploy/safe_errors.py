#!/usr/bin/env python3
"""Reads `journalctl -o json` on stdin and prints only what can't contain client data.

Kept: Lumen's own error records (api/errors.py), and from ordinary Python tracebacks the code
locations and the kind of error. Every other line is dropped, not cleaned, so a line nobody
thought of stays on the server.
"""

import json
import re
import sys
from datetime import datetime, timezone

MARK = "LUMEN_ERROR "
FIELDS = ("action", "kind", "detail", "cause", "at")
LOCATION = re.compile(r'^\s*File "((?:/opt/lumen|/usr/lib/python3)[\w./-]*)", line (\d+), in ([\w<>.]+)$')
KIND = re.compile(r"^((?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*(?:Error|Exception|UnsafeConfig))(?::.*)?$", re.DOTALL)
MISSING_MODULE = re.compile(r"^ModuleNotFoundError: (No module named '[\w.]+')$")
SHOWN = 30
FRAMES = 6


def lines(stream):
    for raw in stream:
        try:
            entry = json.loads(raw)
            message = entry.get("MESSAGE")
            when = datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6, timezone.utc)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if isinstance(message, str):  # journald sends a list of bytes when it isn't plain text
            yield when.strftime("%Y-%m-%d %H:%M:%S UTC"), message


def errors(stream):
    """(time, description) for each error."""
    frames = []
    for when, message in lines(stream):
        if message.startswith(MARK):
            try:
                found = json.loads(message[len(MARK) :])
                yield when, "\n".join(f"  {k}: {found[k]}" for k in FIELDS if found.get(k))
            except (ValueError, AttributeError):
                pass
        elif location := LOCATION.match(message):
            path, line, name = location.groups()
            frames.append(f"{'/'.join(path.split('/')[-2:])}:{line} {name}")
        elif message.startswith("Traceback (most recent call last)"):
            frames = []
        elif frames and (kind := KIND.match(message)):
            missing = MISSING_MODULE.match(message)
            detail = f"\n  detail: {missing[1]}" if missing else ""
            yield when, f"  kind: {kind[1]}{detail}\n  at: {frames[-FRAMES:]}"
            frames = []


def main():
    seen = {}  # the same error again only raises its count
    for when, description in errors(sys.stdin):
        count = seen.pop(description, (0, ""))[0]
        seen[description] = (count + 1, when)
    if not seen:
        print("No errors recorded.")
    for description, (count, when) in list(seen.items())[-SHOWN:]:
        print(f"{when}{f' ({count} times, last shown)' if count > 1 else ''}\n{description}")


if __name__ == "__main__":
    main()
