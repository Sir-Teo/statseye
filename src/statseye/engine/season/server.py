"""The application in a browser on this computer.

    serve(Application(invented(folder), patience=0.8))

It listens on the loopback address alone and answers only requests that
name it, so that a page from elsewhere cannot read it by giving its own
name that address. What is kept can only be changed by the page itself.
Nothing here asks a source, or any other computer, for anything.
"""

import inspect
import json
import sys
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

from ..future import Unsupported
from ..grammar import current
from . import chronicle, dashboard, explorer, operations, people
from .application import Application, Making, Selection
from .explore import explain
from .night import Night, _table
from .page import render
from .timeline import _plays
from .views import VIEWS, _exhibit, _put

PORT = 8765
PAST = "past"
LARGEST = 64 * 1024
"""Bytes of a question or scenario to keep."""
WORKERS = 3
POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; frame-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'self'"
)
"""The pages hold their own scripts and may load nothing from anywhere."""


# The pages there were before, for the same selection.


def _season(app: Application, s: Selection, team, tell) -> str:
    world = app.world(s)
    future = world.future  # Refused before anything is shown, if what was put in cannot be.
    body = explain(world.before, scenario=future if world.changed else None, focus=team,
                   title=world.place.title, note=world.place.note)  # fmt: skip
    return render(body)


def _night(app: Application, s: Selection, team, tell) -> str:
    world = app.world(s)
    place, zone = world.place, ZoneInfo(world.season.competition.zone)
    if not place.hours:
        raise Unsupported("the file has the day of a game and not its hour, so there is no night "
                          "to follow")  # fmt: skip
    games = [f for f in world.season.fixtures if f.starts and None not in f.sides
             and f.starts.astimezone(zone).date() == s.date and f.starts < s.cutoff]  # fmt: skip
    if not games:
        raise Unsupported(f"no game of {s.date} had begun by then")
    start = min(f.starts for f in games)
    end = min(max(f.starts for f in games) + timedelta(hours=4), s.cutoff)
    before = place.read(start).season
    made = Night(
        place.records, place.provider, tuple(f.id for f in games), start, end,
        title=f"{place.title}, {s.date}", note=place.note, invented=place.invented,
        teams=_table(before, "records", "synthetic" if place.invented else "estimated"),
        names=place.names, actors=place.names, planned=place.planned,
        tested="Nobody has tested whether these chances come true. They are learned from the "
               "results known at each moment, and not graded here.",
    )  # fmt: skip
    projector = made.projector(draws=s.draws, seed=s.seed, keep=4, partial=place.partial)
    # Nothing is asked of a time after the cutoff, which the night's own last one can be.
    times = [t for t in made.times(300) if t < end] + [end]
    for n, at in enumerate(times):
        tell(f"{n + 1} of {len(times)} projections")
        projector.at(at)
    return render(dashboard.gather(made, projector, focus=team, tell=tell), "dashboard.html")


def _course(app: Application, s: Selection, team, tell) -> str:
    world = app.world(s)
    place, noons, reading = world.place, app._noons(world.place, s.cutoff), world.reading
    if len(noons) < 2:
        raise Unsupported("the season has not had two days by then")

    def told(id: str):
        versions = place.versions(reading, id)
        return chronicle.Told(tuple(versions), "the records", id, place.names) if versions else None

    year = chronicle.Year(
        place.records, place.provider, noons[0], noons[-1], place.title, place.note,
        place.invented, told, lambda provider: provider, place.planned, hours=place.hours,
    )  # fmt: skip
    projector = year.projector(draws=s.draws, seed=s.seed, keep=2, partial=place.partial)
    return render(chronicle.gather(year, projector, focus=team, tell=tell), "chronicle.html")


def _sports(app: Application, s: Selection, team, tell) -> str:
    """Every sport here, each as of its own last word, and this one as it is selected.

    This one is the very season the other views show, with everything
    that was put into it.
    """
    shown = {}
    for place in app.places.values():
        tell(place.title)
        one = _exhibit(app, place, s if place is app.place(s) else None)
        if place.open is not None:
            reading = place.read(one.season.cutoff)
            done = [f for f in one.season.fixtures if f.status == "settled" and f.id in one.games]
            done = sorted(done, key=lambda f: (f.starts, f.id))[-4:]
            games = {}
            for f in done:
                actions = current(place.versions(reading, f.id))
                policy = _plays(app._beforehand(place, one.season, f), one.season, f)
                games[f.id] = explorer.Played(f.home, f.away, actions, place.rules, policy,
                                              f.starts, f.stage, "the records")  # fmt: skip
            chosen = s if place is app.place(s) else app.select(
                {"sport": place.sport, "competition": place.competition,
                 "cutoff": one.season.cutoff, "draws": s.draws, "seed": s.seed})  # fmt: skip
            at = app.world(chosen)
            if at.refused:
                raise Unsupported(f"{place.title}: {at.refused}")
            future = at.future
            one = replace(one, games=games, season=future.season, provider=future.plan.provider,
                          live=future.plan.live, play=future.plan.play, future=future,
                          put=tuple(_put(at)))  # fmt: skip
        shown[place.sport] = one
    return render(explorer.gather(shown, draws=s.draws, seed=s.seed), "explorer.html")


def _players(app: Application, s: Selection, team, tell) -> str:
    world = app.world(s)
    return render(people.gather(world.place.book(world.season), focus=team), "people.html")


def _service(app: Application, s: Selection, team, tell) -> str:
    if app.service is None:
        raise Unsupported("no service's folder was given")
    return operations.page(operations.operations(app.service), "A projector left running")


PAGES: Mapping[str, Callable] = {
    "season": _season, "night": _night, "chronicle": _course, "explorer": _sports,
    "people": _players, "service": _service,
}  # fmt: skip


def page(app: Application, s: Selection, name: str, team: str | None = None) -> str:
    """One of the single pages, made for a selection. It may still be in the making."""
    make = PAGES.get(name)
    if make is None:
        raise KeyError(f"there is no page called {name!r}. These are: {', '.join(PAGES)}")
    app.allows(f"page/{name}", s)
    return app._job(("page", name, s.id, team), lambda tell: make(app, s, team, tell))


# Answering.


def respond(app: Application, path: str, query: Mapping[str, str]) -> tuple[int, str, str]:
    """The status, the kind and the text that answer a path and what was asked with it.

    What is under ``past`` is of the seasons gone by that stand beside what is on. See ``predict``.
    """
    app, path = _aside(app, path)
    if app is None:
        return 404, "application/json", json.dumps({"refused": "no season gone by was opened"})
    parts = [p for p in path.split("/") if p]
    if not parts:
        return 200, "text/html", shell()
    if len(parts) != 2 or parts[0] not in ("api", "page"):
        return 404, "application/json", json.dumps({"refused": "there is nothing here"})
    asked = dict(query)
    try:
        given = json.loads(asked.pop("s", "null"))
        if given is not None and not isinstance(given, dict):
            raise ValueError("a selection is an object")
        selection = app.select(given)
        if parts[0] == "page":
            return 200, "text/html", page(app, selection, parts[1], asked.get("team") or None)
        return (
            200,
            "application/json",
            json.dumps(app.answer(parts[1], selection, **_given(parts[1], asked)), allow_nan=False),
        )
    except Making as why:
        return 202, "application/json", json.dumps({"making": why.done})
    except (Unsupported, ValueError, KeyError, TypeError) as why:
        if isinstance(why, TypeError):  # Ours, and no fault of who asked.
            raise
        text = str(why.args[0] if isinstance(why, KeyError) and why.args else why)
        return 422, "application/json", json.dumps({"refused": text})


def _aside(app: Application, path: str) -> tuple[Application | None, str]:
    """The application that a path is of, and the rest of the path."""
    if path != f"/{PAST}" and not path.startswith(f"/{PAST}/"):
        return app, path
    return getattr(app, "past", None), path[len(PAST) + 1 :] or "/"


def _given(view: str, asked: Mapping[str, str]) -> dict:
    """What a view takes besides a selection, in its own types. Nothing else may be passed."""
    if view not in VIEWS:
        raise KeyError(f"there is no view called {view!r}")
    takes = dict(list(inspect.signature(VIEWS[view]).parameters.items())[2:])
    if extra := sorted(set(asked) - set(takes)):
        raise ValueError(f"{view} takes no {', '.join(extra)}")
    if missing := [k for k, p in takes.items() if p.default is p.empty and not asked.get(k)]:
        raise ValueError(f"{view} needs {', '.join(missing)}")
    found = {k: v for k, v in asked.items() if v != ""}
    for k in ("n", "back", "days", "ago", "size", "top"):
        if k in found:
            if not found[k].isdecimal() or len(found[k]) > 6:
                raise ValueError(f"{k} is a whole number")
            found[k] = int(found[k])
    if "learn" in found:
        if found["learn"] not in ("0", "1"):
            raise ValueError("learn is 1 or 0")
        found["learn"] = found["learn"] == "1"
    return found


def keep(app: Application, body: Mapping) -> dict:
    """Keep a question or a scenario by name, or forget one. Both are tried before they are kept."""
    if not isinstance(body, dict) or body.get("kind") not in ("questions", "scenarios"):
        raise ValueError("say what is to be kept: questions or scenarios")
    kind, name = body["kind"], body.get("name")
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 80:
        raise ValueError("a name has from 1 to 80 characters")
    name = name.strip()
    if body.get("forget"):
        app.kept.put(kind, name, None)
        return {"forgot": name}
    s = app.select(body.get("selection"))
    here = {"sport": s.sport, "competition": s.competition}
    if kind == "questions":
        text = body.get("text")
        if not isinstance(text, str):
            raise ValueError("a question is kept in words")
        told = app.answer("ask", s, question=text)
        app.kept.put(kind, name, {
            "text": text, "selection": s.to_dict(), "simulation": told["simulation"],
            "then": [a["text"] for a in told["data"]["answers"]],
        })  # fmt: skip
    else:
        if not (s.scenario or s.turned):
            raise ValueError("nothing is put in, so there is no scenario to keep")
        app.world(s).future  # noqa: B018  Refused if it does not hold.
        app.kept.put(kind, name, {**here, "note": str(body.get("note") or "")[:500],
                                  "changes": s.scenario.to_dict(),
                                  "turned": s.turned and s.turned.to_dict()})  # fmt: skip
    return {"kept": name}


def act(app: Application, body: Mapping) -> dict:
    """One step of a round, where a season is travelled, or a chance of something to come. See
    ``travel`` and ``predict``."""
    take = getattr(app, "act", None)
    if take is None:
        raise Unsupported("no season is being travelled here")
    return take(body)


def shell() -> str:
    return render({"title": "StatsEye"}, "application.html")


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "StatsEye", ""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self._ours():
            at = urlsplit(self.path)
            query = dict(parse_qsl(at.query, keep_blank_values=True))
            self._send(*self._work(respond, at.path, query))

    def do_POST(self):
        if not self._ours():
            return
        # A page from elsewhere cannot set this without asking first, and is never allowed to.
        size = self.headers.get("Content-Length", "")
        app, path = _aside(self.server.app, self.path)
        made = None if app is None else {"/api/keep": keep, "/api/act": act}.get(path)
        if self.headers.get("X-StatsEye") != "1" or made is None:
            return self._send(403, "application/json", json.dumps({"refused": "not from here"}))
        if not size.isdecimal() or int(size) > LARGEST:
            return self._send(413, "application/json", json.dumps({"refused": "that is too much"}))
        raw = self.rfile.read(int(size))

        def work(_):
            try:
                return 200, "application/json", json.dumps(made(app, json.loads(raw)))
            except (Unsupported, ValueError, KeyError) as why:
                text = str(why.args[0] if isinstance(why, KeyError) and why.args else why)
                return 422, "application/json", json.dumps({"refused": text})

        self._send(*self._work(work))

    def _ours(self) -> bool:
        """Whether the request names this computer and comes from no page of another place."""
        port = self.server.server_address[1]
        host, origin = self.headers.get("Host"), self.headers.get("Origin")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            why = "this is not its name"
        elif origin is not None and origin != f"http://{host}":
            why = "not from here"
        elif self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin") \
                and urlsplit(self.path).path not in ("/", f"/{PAST}", f"/{PAST}/"):  # fmt: skip
            why = "not from here"  # Another page may link to the first page, and no further.
        else:
            return True
        self.close_connection = True  # What was sent with it is not read.
        self._send(403, "application/json", json.dumps({"refused": why}))
        return False

    def _work(self, make, *args) -> tuple[int, str, str]:
        """In one of a few threads that stay, since each opens the records for itself."""
        try:
            return self.server.pool.submit(make, self.server.app, *args).result()
        except Exception as why:
            print(f"{self.path.split('?')[0]}: {type(why).__name__}: {why}", file=sys.stderr)
            told = {"error": f"{type(why).__name__}: {why}"}
            return 500, "application/json", json.dumps(told)

    def _send(self, status: int, kind: str, text: str) -> None:
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    """One application on one port of this computer. Use it as a context to stop it after."""

    daemon_threads = True

    def __init__(self, app: Application, port: int = PORT):
        self.app, self.pool = app, ThreadPoolExecutor(WORKERS)
        super().__init__(("127.0.0.1", port), _Handler)

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def server_close(self):
        super().server_close()
        self.pool.shutdown(wait=False, cancel_futures=True)


def serve(app: Application, port: int = PORT, *, tell: Callable[[str], None] = print) -> None:
    """Show the application until it is stopped with Ctrl-C."""
    with Server(app, port) as server:
        tell(f"open {server.address}   Ctrl-C stops it")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            tell("stopped")


__all__ = ["PAGES", "Server", "act", "keep", "page", "respond", "serve"]
