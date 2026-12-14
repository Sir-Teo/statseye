import json
from datetime import timedelta
from types import SimpleNamespace

import duckdb
import pytest
from test_forecasts import data, season

from statseye import Ledger, live, nba
from statseye import nba_feeds as feed
from statseye.core import Fact, canonical, digest, instant, stamp
from statseye.live_nba import Predictor, tree_score
from statseye.prospective import check_input

DAY = "2026-02-01"
TIP = instant(DAY + "T23:00:00Z")
AT = TIP - timedelta(minutes=31)
HORIZON = "2026-01-20T00:00:00Z"
GAME = "002123"
MIN = timedelta(minutes=1)


@pytest.fixture
def catalog(tmp_path):
    with duckdb.connect() as db:
        for name, fields in {
            "team_seasons": "select * from (values ('a','AAA','Home',true),('b','BBB','Away',true)) t(team_id,nba_abbrev,full_name,is_nba)",
            "player_seasons": "select t||cast(i as varchar) as player_id, t||' Man '||cast(i as varchar) as name from (values ('a'),('b')) c(t), range(8) n(i)",
            "schedule": f"select '{GAME}' game_id,'{DAY}' game_date,'a' home_team_id,'b' away_team_id",
        }.items():
            db.execute(f"copy ({fields}) to '{tmp_path}/{name}-2026.parquet' (format parquet)")
    return feed.Catalog(tmp_path, 2026)


@pytest.fixture
def params(tmp_path):
    path = tmp_path / "archive.sqlite"
    with Ledger(path) as db:
        for n in range(2024, 2027):
            db.append(season(n))
            db.append(Fact.from_dict(f.to_dict() | {"source": nba.SOURCE}) for f in season(n))
        control, _ = data(db)
    control_file = tmp_path / "model.json"
    control_file.write_text(canonical(control))
    shadow = tmp_path / "shadow.json"
    body = dict(
        keys=["role_min"],
        version="role-shadow-b1",
        control=control["model_id"],
        reported={
            "entry": {"bias": 0, "trees": []},
            "duration": {"bias": 15, "trees": [[[0, 10, 1, 2], [0], [5]]]},
        },
    )
    shadow.write_text(canonical(body | {"id": digest(canonical(body))}))
    return path, control_file, HORIZON, shadow


def board(post=False):
    def odds(line=None):
        return {"close": {"odds": "-110", "line": line}}

    book = dict(
        provider={"id": "100"},
        moneyline=dict(home=odds(), away=odds()),
        total=dict(over=odds("o200.5"), under=odds("u200.5")),
        pointSpread=dict(home=odds("+3"), away=odds("-3")),
    )
    c = dict(
        competitors=[
            {"homeAway": k, "team": {"abbreviation": v}}
            for k, v in [("away", "BBB"), ("home", "AAA")]
        ],
        neutralSite=False,
        status={"type": dict(name="STATUS_FINAL" if post else "STATUS_SCHEDULED", completed=post)},
        odds=[book],
    )
    return {
        "events": [
            dict(season={"type": 2, "year": 2026}, competitions=[c], date=stamp(TIP), id="123")
        ]
    }


def starting():
    def team(t):
        return {
            "teamId": t,
            "players": [
                dict(
                    teamId=t,
                    personId=t + "0",
                    lineupStatus="Expected",
                    position="G",
                    rosterStatus="Active",
                    playerName="Test",
                    timestamp="2026-02-01T10:10:00",
                )
            ],
        }

    return {"games": [dict(gameId=GAME, gameStatus=1, homeTeam=team("a"), awayTeam=team("b"))]}


def result():
    def roster(t, pts):
        players = [
            dict(
                didNotPlay=False,
                athlete={"displayName": t + " Man " + str(i)},
                stats=["48", str(pts), "9-12", "2-5", f"{pts - 20}-4", "5", "6"],
            )
            for i in range(5)
        ]
        keys = "minutes points fieldGoalsMade-fieldGoalsAttempted threePointFieldGoalsMade-threePointFieldGoalsAttempted freeThrowsMade-freeThrowsAttempted rebounds assists".split()
        return {
            "team": {"abbreviation": t.upper() * 3},
            "statistics": [dict(keys=keys, athletes=[*players, dict(didNotPlay=True)])],
        }

    c = dict(
        id="123",
        status={"type": {"completed": True}},
        competitors=[
            {"team": {"abbreviation": "AAA"}, "score": "105"},
            {"team": {"abbreviation": "BBB"}, "score": "100"},
        ],
    )
    return {
        "header": {"competitions": [c]},
        "boxscore": {"players": [roster("a", 21), roster("b", 20)]},
        "pickcenter": [{"provider": {"id": "100"}, "spread": -1.5}],
    }


def fake_pdf(monkeypatch):
    class Page:
        def extract_text(self, visitor_text):
            for x, y, word in [
                (24, 136, "02/01/2026"),
                (200, 136, "BBB@AAA"),
                (265, 136, "Home"),
                (426, 136, "Man 0, a"),
                (587, 136, "Questionable"),
            ]:
                visitor_text(word, None, [0] * 4 + [x, y], None, None)
            return "Injury Report: 02/01/26 05:15 PM"

    import pypdf

    monkeypatch.setattr(pypdf, "PdfReader", lambda _: SimpleNamespace(pages=[Page()]))


def test_injury_match_and_time(catalog, monkeypatch):
    fake_pdf(monkeypatch)
    with pytest.raises(ValueError, match="report time"):
        list(feed.pdf_rows(b"fake", AT))
    data = [
        ("Game Date Game Time", "", "", "", "", ""),
        ("02/01/2026", "BBB@AAA", "Home", "Man 0, a", "Out", ""),
        ("", "", "", "Other, Unknown", "Probable", ""),
        ("", "", "Away", "", "", "NOT YET SUBMITTED"),
    ]
    (item,) = feed.injuries(data, catalog, DAY, AT)
    assert item.value["players"]["a0"]["status"] == "Out"
    assert item.value["unresolved"][0]["status"] == "Probable"
    assert item.value["coverage"]["b"] == "pending"
    for invalid in (data + [data[1]], [], [("02/01/2026", "BBB@AAA", "Home", "Error", "Out", "")]):
        with pytest.raises(ValueError):
            list(feed.injuries(invalid, catalog, DAY, AT))


def test_scoreboard_and_confirmations(catalog):
    assert feed.american(150) == 2.5 and feed.american(-200) == 1.5
    with pytest.raises(ValueError):
        feed.american(25)
    page = board()
    s, money, spread, total = feed.scoreboard(page, catalog, DAY, AT, 2026)
    assert s.value["participants"] == ["a", "b"]
    assert spread.value["line"] == 3 and total.value["line"] == 200.5
    assert money.value["expires_at"] == stamp(AT + timedelta(seconds=150))
    c = page["events"][0]["competitions"][0]
    c["odds"][0]["pointSpread"]["away"]["close"]["line"] = "1"
    assert list(feed.scoreboard(page, catalog, DAY, AT, 2026))[2].value is None
    c["timeValid"] = False
    assert next(feed.scoreboard(page, catalog, DAY, AT, 2026)).value["status"] == "postponed"
    with pytest.raises(ValueError, match="season"):
        list(feed.scoreboard(page, catalog, DAY, AT, 2027))
    page["events"][0]["season"]["type"] = 3
    assert not list(feed.scoreboard(page, catalog, DAY, AT, 2026))
    x = starting()
    x["games"][0]["awayTeam"]["players"][0]["lineupStatus"] = "Confirmed"
    h, a = feed.lineups(x, catalog, DAY)
    assert a.value["players"]["b0"]["lineupStatus"] == "Confirmed"
    x["games"][0]["awayTeam"]["players"][0]["personId"] = "a0"
    with pytest.raises(ValueError):
        list(feed.lineups(x, catalog, DAY))
    x["games"][0]["gameId"] = "002000"
    with pytest.raises(ValueError):
        list(feed.lineups(x, catalog, DAY))


def test_bad_score_rejected(catalog):
    s = next(feed.scoreboard(board(True), catalog, DAY, TIP, 2026))
    raw = result()
    for target, field, val in [
        (raw["header"]["competitions"][0], "id", "x"),
        (raw["header"]["competitions"][0]["competitors"][0], "score", 100),
        (raw["header"]["competitions"][0]["competitors"][0], "score", 99),
    ]:
        old = target[field]
        target[field] = val
        with pytest.raises(ValueError):
            feed.final(raw, catalog, GAME, s.value)
        target[field] = old
    stats = raw["boxscore"]["players"][0]["statistics"][0]["athletes"][0]
    stats["stats"][1] = "98"
    with pytest.raises(ValueError, match="scoring"):
        feed.final(raw, catalog, GAME, s.value)
    stats["athlete"]["displayName"] = "missing"
    with pytest.raises(ValueError, match="unresolved"):
        feed.final(raw, catalog, GAME, s.value)


def test_service_and_grade(ledger, tmp_path, catalog, params, monkeypatch, capsys):
    fake_pdf(monkeypatch)
    model = Predictor(*params)
    at = AT

    def request(url):
        if "summary?" in url:
            data = result()
        elif "scoreboard" in url:
            data = board(at > TIP) if url.endswith("20260201") else {"events": []}
        elif url.endswith(".pdf"):
            return b"pdf", at
        else:
            data = starting()
        return canonical(data).encode(), at

    root = tmp_path / "run"
    service = live.Service(ledger, root, catalog, model, request=request, clock=lambda: at)
    from statseye.prospective import Update, capture, verify_forecasts

    # A second provider supplies a player line, a push and a DNP.
    quotes = [
        Update(
            GAME,
            "price_quote",
            dict(
                market="player_total",
                player_id=pid,
                stat="pts",
                line=line,
                odds={"over": 1.95, "under": 1.95},
                expires_at=stamp(TIP),
            ),
            subject=pid + str(line),
            published=AT,
        )
        for pid, line in [("a0", 20.5), ("a0", 21), ("a6", 20.5), ("unknown", 22)]
    ]
    capture(ledger, model.scope, "other", quotes, received=AT, clock=lambda: AT)
    assert live.run(service, 0) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["forecasts"] == [GAME]
    pin = ledger.watermark
    assert service.cycle()["inserted"] == 0
    (prediction,) = ledger.view(model.scope).at(at, kind="prediction")
    snapshot = check_input(ledger, prediction)
    assert model(snapshot) == prediction.data["output"]
    assert all(
        t["roles"]["challenger"]["play"] == 0.5
        for p, t in model(snapshot)["players"].items()
        if p.startswith("a")
    )
    assert all(
        t["roles"]["baseline"] == t["roles"]["challenger"]
        for p, t in model(snapshot)["players"].items()
        if p.startswith("b")
    )
    at = TIP + 100 * MIN
    completed = service.cycle()
    assert completed["history"] == 17 and not completed["forecasts"]
    assert not completed["errors"]
    scores = live.reports(ledger, model.scope, model.model, at)
    assert scores["30"]["scores"]["n"] == 1
    assert scores["30"]["void_or_push"] == 2
    assert list(scores["30"]["props"].values())[0]["market_brier"] == 0.25
    assert verify_forecasts(ledger, model, at) == 1
    assert scores["30"]["metrics"]["pts/mae"]["n"] == 10
    assert scores["30"]["metrics"]["challenger/minutes_mae"]["n"] == 16
    assert scores["30"]["matched"] and scores["5"]["missed"] == [GAME]
    assert scores["90"]["unknown_at_cutoff"] == [GAME]
    assert ledger.verify() > pin
    assert live.main(["status", "--root", str(root)]) == 0
    assert json.loads(capsys.readouterr().out) == completed
    command = [
        "--root",
        str(root),
        "--archive",
        str(params[0]),
        "--model",
        str(params[1]),
        "--through",
        HORIZON,
        "--shadow",
        str(params[3]),
    ]
    ledger.backup(root / "observations.sqlite")
    monkeypatch.setattr(live, "now", lambda: AT)
    assert live.main(["games", *command]) == 0
    assert json.loads(capsys.readouterr().out)[GAME]["candidates"] == 16
    assert live.main(["history", "--event", GAME, *command]) == 0
    assert any(
        json.loads(line)["kind"] == "prediction" for line in capsys.readouterr().out.splitlines()
    )
    assert live.main(["audit", *command]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] == 1
    with pytest.raises(ValueError, match="no matching"):
        live.main(["audit", "--event", "missing", *command])
    with pytest.raises(SystemExit):
        live.main(["history", *command])
    with pytest.raises(ValueError, match="boundary"):
        model.prepare(ledger.view(model.scope, mode="historical"), at)


def test_transport_and_restart(tmp_path, catalog, params, monkeypatch, capsys):
    root = tmp_path / "local"
    args = [
        "--root",
        str(root),
        "--catalog",
        str(tmp_path),
        "--archive",
        str(params[0]),
        "--model",
        str(params[1]),
        "--through",
        HORIZON,
    ]

    class Page:
        headers = {"Date": "Sun, 01 Feb 2026 21:00:00 GMT"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self, n):
            return b'{"events":[]}'

    monkeypatch.setattr(live, "urlopen", lambda url, timeout: Page())
    assert live.main(["once", *args]) == 1
    assert "stale" in json.loads(capsys.readouterr().out)["errors"][0]["error"]
    assert live.main(["grade", *args]) == 0
    assert json.loads(capsys.readouterr().out)["30"]["scores"]["n"] == 0
    with pytest.raises(SystemExit):
        live.main(["run", *args, "--interval", "1"])
    monkeypatch.setattr(live, "LIMIT", 3)
    with pytest.raises(ValueError, match="oversized"):
        live.fetch("fake")
    with pytest.raises(ValueError):
        Predictor(params[0], params[1], "2024-01-20T00:00:00Z")
    params[3].write_text('{"id":"bad"}')
    with pytest.raises(ValueError, match="shadow"):
        Predictor(*params)
    with pytest.raises(ValueError, match="tree"):
        tree_score({"trees": [[[0, 1, 0, 0]]], "bias": 0}, [0])


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("status", ["Expected", "Confirmed"])
def test_lineup_position_and_roster_are_distinct(catalog, reverse, status):
    x = starting()
    players = x["games"][0]["homeTeam"]["players"]
    players[0]["lineupStatus"] = status
    entry = dict(players[0], position="", lineupStatus="Confirmed")
    players.append(entry)
    if reverse:
        players.reverse()
    home, _ = feed.lineups(x, catalog, DAY)
    p = home.value["players"]["a0"]
    assert p["position"] == "G" and p["lineupStatus"] == status
    entry["rosterStatus"] = "Inactive"
    home, _ = feed.lineups(x, catalog, DAY)
    p = home.value["players"]["a0"]
    assert not p["position"] and p["rosterStatus"] == "Inactive"
    entry["playerName"] = "Different player"
    with pytest.raises(ValueError, match="ambiguous"):
        list(feed.lineups(x, catalog, DAY))
    entry.update(playerName="Test", position="C", rosterStatus="Active")
    with pytest.raises(ValueError, match="ambiguous"):
        list(feed.lineups(x, catalog, DAY))


def test_final_coaches_decision(catalog):
    schedule = next(feed.scoreboard(board(True), catalog, DAY, TIP, 2026)).value
    raw = result()
    before = feed.final(raw, catalog, GAME, schedule)
    stats = raw["boxscore"]["players"][0]["statistics"][0]
    reserve = dict(
        didNotPlay=False,
        starter=False,
        reason="COACH'S DECISION",
        athlete={"displayName": "Unknown reserve"},
        stats=["-", "0", "0-0", "0-0", "0-0", "0", "0"],
    )
    stats["athletes"].append(reserve)
    assert feed.final(raw, catalog, GAME, schedule) == before
    for override in (
        dict(starter=True),
        dict(reason=None),
        dict(stats=["-", "0", "0-1", "0-0", "0-0", "0", "0"]),
        dict(stats=["-", "0", "0-0", "0-0", "0-0", "1", "0"]),
    ):
        stats["athletes"][-1] = reserve | override
        with pytest.raises(ValueError, match="ambiguous participation"):
            feed.final(raw, catalog, GAME, schedule)
    stats["keys"][-1] = "points"
    with pytest.raises(ValueError, match="duplicate box"):
        feed.final(raw, catalog, GAME, schedule)


def test_lineup_quarantine_is_game_atomic(catalog):
    from copy import deepcopy

    good = starting()["games"][0]
    bad = deepcopy(good)
    bad["gameId"] = "002999"
    bad["awayTeam"]["teamId"] = "c"
    bad["awayTeam"]["players"][0]["personId"] = "a0"
    catalog.games[DAY, "a", "c"] = "002999"
    quarantine = []
    rows = list(
        feed.lineups({"games": [bad, good, None]}, catalog, DAY, on_error=quarantine.append)
    )
    assert [v.event for v in rows] == [GAME, GAME]
    assert [v["row"] for v in quarantine] == [0, 2]
    assert not list(feed.lineups({"games": [good, good]}, catalog, DAY, on_error=quarantine.append))


def test_unpublished_lineup_retry_is_bounded_and_logged(ledger, tmp_path, catalog, params):
    from urllib.error import HTTPError

    at = instant(DAY + "T10:57:00Z")

    def unavailable(url):
        raise HTTPError(url, 403, "not published", {}, None)

    service = live.Service(
        ledger, tmp_path, catalog, Predictor(*params), request=unavailable, clock=lambda: at
    )
    service.errors, service.log, service.count = [], [], 0
    service.collect("lineup", None, lineup_day=DAY)
    assert not service.errors and service.log[-1]["waiting_for_publication"] == 403
    assert service.due["lineup"] == at + 3 * MIN
    service.collect("lineup", None, lineup_day=DAY)
    assert len(service.log) == 1
    at += 3 * MIN
    service.collect("lineup", None, lineup_day=DAY)
    assert len(service.errors) == 1 and service.due["lineup"] == at + MIN
    service.collect("other", None)
    assert len(service.errors) == 2


def test_exchange_throttle_stops_sweep_and_obeys_retry_after(ledger, tmp_path, catalog, params):
    from urllib.error import HTTPError

    calls = []

    def limited(url):
        calls.append(url)
        raise HTTPError(url, 429, "limit", {"Retry-After": "300"}, None)

    service = live.Service(
        ledger, tmp_path, catalog, Predictor(*params), request=limited, clock=lambda: AT
    )
    service.errors, service.log, service.count = [], [], 0
    service.collect_books({})
    service.collect_books({})
    assert len(calls) == 1
    assert len(service.errors) == 1
    assert service.due["exchange"] == AT + 5 * MIN
    assert len(service.market_status) == len(live.exchange.SERIES)
