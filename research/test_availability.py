from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from research.availability.activity import activity
from research.availability.data import listing
from research.availability.pilot import summarize
from research.availability.receipt import latest, listings
from research.availability.transfer import predict
from statseye.core import instant
from statseye.exchange import SERIES, url


def record():
    cut = "2026-12-13T19:30:00Z"
    q = dict(cutoff=cut, watermark=10, starts="2026-12-13T20:00:00Z", teams=["h", "a"])
    cat = SimpleNamespace(teams={"BKN": "h", "BOS": "a"}, player=lambda name: "1")
    pages = []
    for s in SERIES:
        page = dict(response_at=cut, received_at=cut, url=url(s), sha256="abc")
        pages.append(dict(series=s, pages=[page], requested_at=cut))
    poll = dict(finished=cut, watermark=10, requests=pages, exchange=dict.fromkeys(SERIES))
    return q, cat, poll


def reader(page):
    s = page["url"].split("series_ticker=")[1].split("&")[0]
    group = s + "-26DEC13BOSBKN"
    r = dict(
        event_ticker=group,
        ticker=group + "-BOSPLAYER-5",
        market_type="binary",
        yes_sub_title="Player: 5+",
        floor_strike=4.5,
        strike_type="greater",
        created_time="2026-12-13T15:30:00Z",
        open_time="2026-12-13T16:30:00Z",
    )
    return dict(cursor="", markets=[r])


def test_exact_polls_and_late_entries():
    row, cat, poll = record()
    assert (
        latest(
            [poll, dict(poll, watermark=11), dict(poll, finished=row["starts"])],
            instant(row["cutoff"]),
            10,
        )
        is poll
    )
    tab, details = listings(poll, row, cat, {"1": {"team": "a"}}, reader)
    np.testing.assert_array_equal(tab, [[1, 1, 1, 1, 1, 3]])
    assert details["reason"] is None

    def late(page):
        answer = reader(page)
        answer["markets"][0]["open_time"] = row["starts"]
        return answer

    with pytest.raises(ValueError):
        listings(poll, row, cat, {"1": {"team": "a"}}, late)


@pytest.mark.parametrize(
    "scenario", ["missing", "bad_cursor", "stale", "duplicate", "late", "watermark"]
)
def test_reject_invalid_listing_snapshot(scenario):
    row, cat, poll = record()
    first = poll["requests"][0]
    if scenario == "missing":
        poll["requests"].pop()
    if scenario == "stale":
        first["pages"][0]["response_at"] = "2026-12-13T19:26:59Z"
    if scenario == "duplicate":
        poll["requests"][-1] = deepcopy(first)
    if scenario == "late":
        poll["finished"] = row["starts"]
    if scenario == "watermark":
        poll["watermark"] += 1

    def read(page):
        return dict(reader(page), cursor="more" if scenario == "bad_cursor" else "")

    with pytest.raises(ValueError):
        listings(poll, row, cat, {"1": {"team": "a"}}, read)


def test_unavailable_book_cannot_correct_a_forecast():
    a = dict(
        event=np.array(["one"]),
        role=np.ones(1),
        fraction=np.ones(1),
        recent=np.ones(1),
        priorblind=np.array([0.4]),
        statusblind=np.zeros((1, 5)),
        listing30=np.zeros((1, 6)),
    )
    from research.availability.models import metadata

    _, arms, _ = metadata(a, "blind")
    models = {"blind": {k: dict(slopes=[1] * v.shape[1]) for k, v in arms.items()}}
    out, _ = predict(a, models, "blind")
    assert out["sports"][0] > 0.4
    assert out["listed"][0] == out["combined"][0] == 0.4


def test_listing_boundary_and_cleared_market():
    a = dict(cut=np.array([600]))
    t = dict(opened=np.array([600, 600.01]), index=np.zeros(2, int), stat=np.array([0, 1]))
    np.testing.assert_array_equal(listing(a, t, 30), [[1, 0, 0, 0, 0, 0]])
    bars = np.full((1, 11, 5), np.nan)
    bars[..., 4] = 0
    bars[0, 8] = [0.51, 0.5, 0.5, 4, 1]
    before, _ = activity(np.array([0]), bars, 2, 30)
    assert before[0, 2] and not before[1].any()
    bars[0, 9, 4] = 1
    after, _ = activity(np.array([0]), bars, 2, 30)
    assert after[0, 0] and not after[0, 2]


def test_early_grade_has_no_pass_and_single_week_cannot_pass():
    p = dict(W9=0.3, sports=0.4, listed=0.5, combined=0.9)
    v = dict(listed=1, p={"blind": p, "30": p})
    batch = [
        (
            dict(
                event="game",
                players={"one": v},
                cutoff="2026-12-13T19:30:00Z",
                receipt={"reason": None},
            ),
            {"one": 30},
        )
    ]
    assert summarize(batch, False)["passed"] is None
    assert summarize(batch, True)["passed"] is False
