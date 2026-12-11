"""Programme and year of study of a student, from the student ID.

The list lives in programs.js, shared with the front end: the JSON object assigned to window.HD_PROGRAMS is read here.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

_FILE = Path(__file__).with_name("programs.js")
_ID_RE = re.compile(r"([0-9]{2})([0-9]{4})[0-9]{3}")


@lru_cache(maxsize=1)
def directory() -> dict:
    text = _FILE.read_text(encoding="utf-8")
    start = re.search(r"window\.HD_PROGRAMS\s*=\s*\{", text).end() - 1
    body = text[start:text.rindex("}") + 1]
    return json.loads(body)


def programs() -> dict[str, dict]:
    """code -> {"en", "kk", "ru", "demo"}"""
    return directory()["programs"]


def profile(login: str | None) -> tuple[str | None, int | None]:
    """(programme code, year of study) of a student ID; (None, None) for staff, visitors and unknown formats.
    The team's accounts ("fixed") keep their own profile; for everyone else the year comes from the first two digits
    and the programme from the next four (an unknown programme code gives None)."""
    d = directory()
    if login in d["fixed"]:
        f = d["fixed"][login]
        return f["prog"], f["year"]
    m = _ID_RE.fullmatch(login or "")
    if not m:
        return None, None
    prog = m.group(2) if m.group(2) in d["programs"] else None
    return prog, d["years"].get(m.group(1))
