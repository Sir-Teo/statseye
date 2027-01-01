"""What the page asks and what it is told, whoever carries it.

:mod:`statseye.gui.server` carries it over HTTP on this computer. :mod:`statseye.gui.within` does
so inside a browser, where the program runs in the page itself and there is no server.
"""

import json
import sys
import traceback
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import unquote

from .. import rounds
from ..core import canonical, parse_json
from ..league_blend import DRAW_MODES, SPORTS
from ..race import LEAST as MINIMUM_FIELDS
from .desk import Desk, Needed
from .read import COLUMNS, LARGEST, Refused
from .samples import SAMPLES, practice
from .work import sentence


def start() -> dict:
    """What the page shows before a file is open."""
    try:
        release = version("statseye")
    except PackageNotFoundError:
        release = "source"
    return {
        "version": release,
        "columns": {k: [dict(name=n, needed=need, what=what) for n, need, what in some]
                    for k, some in COLUMNS.items()},
        "samples": [dict(id=k, title=title, what=what) for k, (title, what, _) in SAMPLES.items()],
        "largest": LARGEST,
        "minimum_fields": MINIMUM_FIELDS,
        "blend": {"sports": SPORTS, "draws": DRAW_MODES},
    }  # fmt: skip


def _names(text: str) -> dict[str, str]:
    """Which column is which, as the page tells it."""
    try:
        found = json.loads(text or "{}")
    except ValueError:
        found = None
    if not isinstance(found, dict) or not all(isinstance(v, str) for v in found.values()):
        raise Refused("Say which column is which once more.")
    return {k: v for k, v in found.items() if v}


def get(desk: Desk, path: str, asked: Mapping[str, str]) -> dict:
    """Whatever can be asked without beginning any work."""
    if path == "api/start":
        return start() | {"first": desk.first, "today": datetime.now(UTC).date().isoformat()}
    if path == "api/practice":
        return practice()
    if path in ("api/file", "api/work") or path.startswith("api/ask/"):
        asked = dict(asked)
        file = desk.of(asked.pop("file", ""))
        if path == "api/file":
            return file.told()
        return file.working() if path == "api/work" else file.ask(path[8:], asked)
    raise LookupError


def post(desk: Desk, path: str, asked: Mapping[str, str], raw: bytes) -> dict:
    """Whatever opens a file, or begins or ends work on one."""
    match path:
        case "api/round" | "api/score-rounds":
            opened = desk.of(asked.get("file", ""))
            try:
                if path == "api/score-rounds":
                    return rounds.grade(opened.file, parse_json(raw.decode("utf-8-sig")))
                if raw:
                    raise ValueError("Use the predictions already calculated for this file")
                for field in ("promotion", "practice"):
                    if asked.get(field, "0") not in ("0", "1"):
                        raise ValueError(f"Invalid {field} setting")
                options = dict(
                    sport=asked.get("sport", ""), draws=asked.get("draws", "auto")
                )
                promotion = asked.get("promotion") == "1"
                result = opened.ask(
                    "adaptive_promotion" if promotion else "adaptive",
                    dict(about=asked.get("about", ""), **options),
                )
                return rounds.issue(
                    opened.file, result, **options, promotion=promotion,
                    practice=asked.get("practice") == "1", day=asked.get("date", ""),
                )
            except Needed:
                raise Refused("Finish calculating Blend before saving a round.") from None
            except (ValueError, RecursionError, OverflowError) as why:
                raise Refused(sentence(why)) from None
        case "api/open":
            return desk.open(raw, unquote(asked.get("name", ""))[:200]).told()
        case "api/again":
            return desk.again(asked.get("held", ""), _names(asked.get("names", "")),
                              asked.get("way", ""),
                              blank_as_dnf=asked.get("blank_as_dnf") == "1").told()  # fmt: skip
        case "api/sample":
            return desk.sample(asked.get("name", "")).told()
        case "api/learn":
            file = desk.of(asked.get("file", ""))
            return {"key": file.learn(
                asked.get("what", ""), asked.get("about", ""),
                sport=asked.get("sport"), draws=asked.get("draws", "auto")
            )}
        case "api/stop":
            file = desk.of(asked.get("file", ""))
            file.stop(asked.get("job", ""))
            return file.working()
    raise LookupError


def respond(make: Callable, *given) -> tuple[int, str]:
    """What ``make`` answers as a status and its JSON. The path comes first in ``given``."""
    try:
        result = make(*given)
        # Keep the download identical to the CLI record and its reload size check.
        return 200, canonical(result) if given[0] == "api/round" else json.dumps(result, allow_nan=False)
    except Needed as why:
        return 202, json.dumps({"needs": why.key, "job": why.job})
    except Refused as why:
        return 422, json.dumps({"refused": str(why), **why.more})
    except Exception as why:
        if type(why) is LookupError:
            return 404, json.dumps({"refused": "There is nothing here."})
        traceback.print_exc(file=sys.stderr)  # Ours, and no fault of who asked.
        return 500, json.dumps({"refused": f"This went wrong inside StatsEye: {type(why).__name__}: {why}."})


__all__ = ["get", "post", "respond", "start"]
