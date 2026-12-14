import json
from urllib.parse import parse_qs, urlparse

import pytest
import test_live
from test_live import (
    AT,
    GAME,
    HORIZON,
    MIN,
    TIP,
    board,
    fake_pdf,
    result,
    starting,
)

from statseye import exchange, live
from statseye.core import canonical, digest, stamp
from statseye.live_nba import Predictor
from statseye.prospective import verify_forecasts
from statseye.rotation_trial import VERSION, Trial, adjusted, five

catalog = test_live.catalog
params = test_live.params

TAG = "KXNBAPTS"
GAMES = {GAME: dict(participants=["a", "b"], starts_at=stamp(TIP))}


def market(line=10, series=TAG):
    event = series + "-26FEB01BBBAAA"
    return dict(
        event_ticker=event,
        ticker=f"{event}-AAAAM0-{line}",
        market_type="binary",
        strike_type="greater",
        floor_strike=line - 0.5,
        yes_sub_title=f"a Man 0: {line}+",
        updated_time=stamp(AT - MIN),
        open_time=stamp(AT - MIN),
        close_time=stamp(TIP + MIN),
        status="active",
        yes_ask_dollars=".6",
        no_ask_dollars=".45",
        yes_ask_size_fp="12",
        yes_bid_size_fp="11",
    )


def pages(*rows, at=AT):
    return [("test", b"", at, list(rows), at)]


def test_refresh_pages_and_time(catalog):
    def request(url):
        page2 = "cursor=next" in url
        return (
            canonical(
                dict(markets=[market(20 if page2 else 10)], cursor="" if page2 else "next")
            ).encode(),
            AT,
            AT,
        )

    observed = exchange.retrieve(TAG, request)
    assert len(observed) == 2
    updates, info = exchange.snapshots(TAG, observed, catalog, GAMES, AT)
    assert info["accepted"] == 2 and updates[0].value["stat"] == "pts"
    with pytest.raises(ValueError, match="cursor"):
        exchange.retrieve(TAG, lambda url: request("first"))
    with pytest.raises(ValueError, match="malformed"):
        exchange.retrieve(TAG, lambda url: (b'{"markets":{}}', AT, AT))
    with pytest.raises(ValueError, match="stale"):
        exchange.snapshots(TAG, observed, catalog, GAMES, AT + 2 * MIN)
    with pytest.raises(ValueError, match="duplicate"):
        exchange.snapshots(TAG, pages(market(), market()), catalog, GAMES, AT)
    with pytest.raises(ValueError, match="ambiguous"):
        exchange.snapshots(TAG, observed, catalog, GAMES | {"another": GAMES[GAME]}, AT)
    rows = [
        market() | {"event_ticker": "different"},
        market(2) | {"yes_sub_title": "a Man 0: 7+"},
        market(3) | {"status": "inactive"},
        market(4) | {"yes_sub_title": "Unknown: 4+"},
        market(5) | {"yes_ask_dollars": "NaN"},
        market(6) | {"yes_bid_size_fp": "0"},
        market(7) | {"no_ask_dollars": ".1"},
        market(8) | {"updated_time": stamp(AT + MIN)},
    ]
    replacement, info = exchange.snapshots(TAG, pages(*rows), catalog, GAMES, AT)
    assert not replacement[0].value["quotes"]
    assert info["skipped"] == {"identity": 1, "contract": 1, "timing": 2, "incomplete": 3}
    assert info["unresolved"] == ["Unknown"]


def test_central_is_independent_of_model_and_final():
    rows = {
        "a": ["a", 1.5, 0.55, 0.55, 0.1],
        "b": ["a", 2.5, 0.9, 0.15, 0.8],
        "c": ["a", 3.5, 0.52, 0.52, 0.66],
        "d": ["b", 2.5, 0.35, 0.7, 0.5],
    }
    assert exchange.central(rows) == {"c", "d"}
    rows["b"][-1] = 0.99
    assert exchange.central(rows) == {"c", "d"}
    book = dict(expires_at=stamp(AT + MIN), quotes=rows, unmatched=1)
    y = {"a": dict(min=15, pts=3)}
    comparison = exchange.comparison(
        [(GAME, AT, {"pts": book}, y), (GAME, AT + MIN, {"pts": book}, y)]
    )
    assert comparison["skipped"] == dict(no_model=2, expired=4, no_positive_minutes_or_stat=1)
    assert comparison["stats"]["pts"]["central"] == dict(
        n=1, market_brier=0.25, model_brier=0.66**2
    )
    assert comparison["stats"]["pts"]["all"]["n"] == 3


def test_live_books_and_lineup_trial(ledger, catalog, params, tmp_path, monkeypatch, capsys):
    fake_pdf(monkeypatch)
    model = Predictor(*params)
    trial_file = tmp_path / "trial.json"
    model_body = dict(
        version=VERSION, shadow=model.shadow["id"], through=HORIZON, weights=[0, 0, 5, 0, 0]
    )
    trial_file.write_text(canonical(model_body | {"id": "wrong"}))
    with pytest.raises(ValueError):
        Trial(model, trial_file)
    trial_file.write_text(canonical(model_body | {"id": digest(canonical(model_body))}))
    trial = Trial(model, trial_file)
    root = tmp_path / "work"
    at = AT

    def request(url):
        if url.startswith(exchange.BASE):
            series = parse_qs(urlparse(url).query)["series_ticker"][0]
            obj = dict(cursor="", markets=[market(series=series), market(19, series)])
        elif "scoreboard" in url:
            obj = board(at > TIP) if url.endswith("20260201") else {"events": []}
        elif "summary?" in url:
            obj = result()
        elif url.endswith(".pdf"):
            return b"pdf", at
        else:
            obj = starting()
            roster = obj["games"][0]["homeTeam"]["players"]
            roster[:] = [
                roster[0] | dict(personId=f"a{i}", lineupStatus="Confirmed") for i in range(5)
            ]
        return canonical(obj).encode(), at

    service = live.Service(
        ledger,
        root,
        catalog,
        model,
        request=request,
        clock=lambda: at,
        with_exchange=True,
        trial=trial,
    )
    status = service.cycle()
    assert status["errors"] == [] and len(status["exchange"]) == 5
    assert service.cycle()["inserted"] == 0
    assert verify_forecasts(ledger, trial, AT) == 1
    assert verify_forecasts(ledger, model, AT) == 1
    pair = {f.subject: f.data["output"] for f in ledger.view(model.scope).at(at, kind="prediction")}
    assert pair[trial.model]["confirmed"] == ["a"]
    a = pair[trial.model]["players"]["a0"]["roles"]
    assert a["lineup"]["minutes"] == pytest.approx(a["reference"]["minutes"] + 5)
    b = pair[trial.model]["players"]["b0"]["roles"]
    assert b["lineup"] == b["reference"]
    assert len(pair[model.model]["books"]) == 5
    ledger.backup(root / "observations.sqlite")
    args = [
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
        "--trial",
        str(trial_file),
    ]
    monkeypatch.setattr(live, "now", lambda: at)
    live.main(["props", *args])
    assert len(json.loads(capsys.readouterr().out)) == 5
    live.main(["audit", *args])
    assert json.loads(capsys.readouterr().out)["trial_verified"] == 1
    at = AT + 4 * MIN
    live.main(["props", *args])
    assert json.loads(capsys.readouterr().out) == []

    def failed(url):
        if url.startswith(exchange.BASE):
            raise TimeoutError("outage")
        return request(url)

    service.request = failed
    assert len(service.cycle()["errors"]) >= 5
    at = TIP + 115 * MIN
    service.request = request
    assert not service.cycle()["errors"]
    score = live.reports(ledger, model.scope, model.model, at, trial.model)["30"]
    assert score["exchange"]["stats"]["pts"]["all"]["n"] == 2
    assert score["exchange"]["stats"]["pts"]["central"]["n"] == 1
    assert score["lineup_trial"]["metrics"]["starter_reference/minutes_mae"]["n"] == 5
    assert score["lineup_trial"]["metrics"]["lineup/minutes_mae"]["n"] == 16


def test_adjustments_and_missing_lineup():
    assert adjusted([0, 0, 100, 0, 0], 10, 0.5, True) == 48
    assert not five({str(i): dict(position="G", lineupStatus="Expected") for i in range(5)})
    assert not five({str(i): dict(position="G", lineupStatus="Confirmed") for i in range(4)})


def test_login_controls_are_reversible_and_scoped(tmp_path):
    import plistlib
    import runpy
    from pathlib import Path

    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/live_service.py"))
    path = tmp_path / (launch["LABEL"] + ".plist")
    spec = plistlib.dumps(dict(WorkingDirectory=str(launch["ROOT"])))
    path.write_bytes(spec)
    login = tmp_path / "launch" / path.name
    launch["login_config"]("enable-login", tmp_path, login)
    assert login.read_bytes() == spec
    launch["login_config"]("disable-login", tmp_path, login)
    assert not login.exists()
    login.write_bytes(b"another job")
    with pytest.raises(ValueError):
        launch["login_config"]("enable-login", tmp_path, login)
    assert login.read_bytes() == b"another job"
