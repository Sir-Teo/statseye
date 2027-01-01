"""The page on this computer, and what it asks.

It listens on the loopback address alone and answers only requests that name it, as the season
application does (:mod:`statseye.engine.season.server`), so no page from elsewhere can read it by
giving its own name that address. Whatever begins work has to be sent by the page itself. No path
that is asked for is ever opened: the page is a few files that are named below, and a file of scores
comes as the bytes of a request.
"""

import json
import sys
import traceback
from collections.abc import Mapping
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files
from urllib.parse import parse_qsl, unquote, urlsplit

from .. import rounds
from ..core import canonical, parse_json
from ..league_blend import DRAW_MODES, SPORTS
from ..race import LEAST as MINIMUM_FIELDS
from .beside import Beside, check
from .desk import Desk, Needed
from .read import COLUMNS, LARGEST, Refused
from .samples import SAMPLES, csv_of, practice
from .work import sentence

PORT = 8766
KINDS = {"html": "text/html", "css": "text/css", "js": "text/javascript"}
PAGE = ("index.html", "style.css", "spread.css", "spread.js", "picture.js", "app.js")
"""The files of the page. A recording is these, ``kit.css`` and a full ``recorded.js``."""
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
          "img-src 'self' data:; base-uri 'none'; form-action 'none'; "
          "frame-ancestors 'none'")  # fmt: skip
"""The page has no script or style of its own inside, and may load nothing from anywhere else."""
SMALL = 64 * 1024
"""Bytes of an address with its question."""


def page_files() -> dict[str, str]:
    """Each file of the page with its text. The colours are those of the season application."""
    here = files(__package__) / "page"
    out = {name: (here / name).read_text("utf-8") for name in PAGE}
    kit = files("statseye.engine.season") / "kit.css"
    return out | {"kit.css": kit.read_text("utf-8")}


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


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "StatsEye", ""
    protocol_version = "HTTP/1.1"
    timeout = 120

    def do_GET(self):
        at = urlsplit(self.path)
        if not self._ours():
            return
        path = at.path.removeprefix("/") or "index.html"
        if path in self.server.page:
            kind = KINDS[path.rpartition(".")[2]]
            return self._send(200, kind, self.server.page[path].encode())
        if path.removesuffix(".csv") in SAMPLES and path.endswith(".csv"):
            return self._send(200, "text/csv", csv_of(path[:-4]).encode(),
                              {"Content-Disposition": f'attachment; filename="{path}"'})
        self._answer(self._get, path, dict(parse_qsl(at.query, keep_blank_values=True)))

    def do_POST(self):
        size = self.headers.get("Content-Length", "0")
        # A page from elsewhere cannot set this without asking first, and is never allowed to.
        if self.headers.get("X-StatsEye") != "1":
            return self._refuse(403, "not from here")
        if not self._ours():
            return
        if "Transfer-Encoding" in self.headers or not size.isdecimal():
            return self._refuse(411, "Say how long it is.")
        if int(size) > LARGEST:
            return self._refuse(413, f"The file is larger than {LARGEST >> 20} MB.")
        raw, at = self.rfile.read(int(size)), urlsplit(self.path)
        asked = dict(parse_qsl(at.query, keep_blank_values=True))
        self._answer(self._post, at.path.removeprefix("/"), asked, raw)

    def _get(self, path: str, asked: Mapping[str, str]) -> dict:
        desk = self.server.desk
        if path == "api/start":
            return start() | {"first": desk.first, "today": datetime.now(UTC).date().isoformat()}
        if path == "api/practice":
            return practice()
        if path == "api/explore":
            if "file" not in asked:
                return self.server.beside.told()
            if asked["file"] != self.server.shown:
                return dict(state="off", address=None, said="Another file was opened in it since.")
            return self.server.mine.told()
        if path in ("api/file", "api/work") or path.startswith("api/ask/"):
            asked = dict(asked)
            file = desk.of(asked.pop("file", ""))
            if path == "api/file":
                return file.told()
            return file.working() if path == "api/work" else file.ask(path[8:], asked)
        raise LookupError

    def _post(self, path: str, asked: Mapping[str, str], raw: bytes) -> dict:
        desk = self.server.desk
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
            case "api/explore":
                if "file" not in asked:
                    self.server.beside.start()
                    return self.server.beside.told()
                return self._own(asked["file"], asked)
        raise LookupError

    def _own(self, id: str, asked: Mapping[str, str]) -> dict:
        """The file's own season in the season application, once it is sure to be one."""
        file = self.server.desk.of(id)
        if file.file.kind != "games":
            raise Refused("A file of races has no season of two sides to explore.")
        given = dict(rows=file.file.rows, lines=file.file.lines, name=file.file.name,
                     points=asked.get("points") or "1-0-0", competition=asked.get("about", ""),
                     season=asked.get("season", ""), level=asked.get("level", ""),
                     adjust=asked.get("adjust", ""))  # fmt: skip
        try:
            check(given)
        except ValueError as why:
            raise Refused(sentence(why)) from None
        self.server.mine.start(given)
        self.server.shown = id
        return self.server.mine.told()

    def _answer(self, make, *given) -> None:
        try:
            result = make(*given)
            # Keep the download identical to the CLI record and its reload size check.
            status = 200
            told = canonical(result) if given[0] == "api/round" else json.dumps(result, allow_nan=False)
        except Needed as why:
            status, told = 202, {"needs": why.key, "job": why.job}
        except Refused as why:
            status, told = 422, {"refused": str(why), **why.more}
        except LookupError as why:
            if type(why) is not LookupError:  # Ours, and no fault of who asked.
                return self._broke(why)
            status, told = 404, {"refused": "There is nothing here."}
        except Exception as why:
            return self._broke(why)
        told = told if isinstance(told, str) else json.dumps(told)
        self._send(status, "application/json", told.encode())

    def _broke(self, why: Exception) -> None:
        traceback.print_exc(file=sys.stderr)
        self._refuse(500, f"This went wrong inside StatsEye: {type(why).__name__}: {why}.")

    def _ours(self) -> bool:
        """Whether the request names this computer and comes from no page of another place."""
        port = self.server.server_address[1]
        names = f"127.0.0.1:{port}", f"localhost:{port}"
        host, origin = self.headers.get("Host"), self.headers.get("Origin")
        if host not in names:
            self._refuse(403, "this is not its name")
        elif origin is not None and origin != f"http://{host}":
            self._refuse(403, "not from here")
        elif self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin") \
                and self.path != "/":  # fmt: skip
            # Another page may link here. It may not have anything else fetched.
            self._refuse(403, "not from here")
        elif len(self.path) > SMALL:
            self._refuse(414, "that is too much")
        else:
            return True
        return False

    def _refuse(self, status: int, said: str) -> None:
        """What was sent with it is not read, so nothing more can come over this connection."""
        self.close_connection = True
        self._send(status, "application/json", json.dumps({"refused": said}).encode(),
                   {"Connection": "close"})  # fmt: skip

    def _send(self, status: int, kind: str, raw: bytes, more: Mapping[str, str] | None = None):
        self.send_response(status)
        for name, value in {
            "Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(raw)),
            "Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store", **(more or {}),
        }.items():  # fmt: skip
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    """The page on one port of this computer. As a context, it stops with all its work."""

    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, desk: Desk | None = None, port: int = PORT):
        self.desk, self.beside, self.mine = desk or Desk(), Beside(), Beside()
        self.shown = ""  # The file whose season is in ``mine``.
        self.page = page_files() | {"recorded.js": "// Nothing is recorded: a program answers.\n"}
        super().__init__(("127.0.0.1", port), _Handler)

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError | TimeoutError):  # A page was closed.
            super().handle_error(request, client_address)

    def server_close(self):
        super().server_close()
        self.desk.close()
        self.beside.close()
        self.mine.close()


__all__ = ["PAGE", "PORT", "Server", "page_files", "start"]
