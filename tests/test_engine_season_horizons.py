"""Every horizon from one place, and every answer from the seasons every page shows."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye.core import Fact, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import horizons
from statseye.engine.season.application import Application
from statseye.engine.season.horizons import future
from statseye.engine.season.places import league
from statseye.engine.season.server import respond
from statseye.engine.season.timeline import Records
from statseye.ledger import Ledger

DRAWS = 400
EARLY = "2026-11-03T18:00:00Z"
NIGHT = "2026-11-18T00:35:00Z"
"""Two semifinals are on."""
GAME = "1-4-game-2"
ORDER = ["action", "period", "game", "player", "day", "week", "season", "postseason", "honours",
         "seasons", "what if"]  # fmt: skip


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("ahead") / "four.sqlite")


@pytest.fixture(scope="module")
def app(place):
    return Application([place])


def first_day(f):
    """The first day with a game still to come."""
    cutoff = f.season.cutoff
    return min(x.starts.astimezone(f.zone).date() for x in f.season.fixtures
               if x.result is None and x.starts and x.starts >= cutoff)  # fmt: skip


def test_every_horizon_is_said_and_what_cannot_be_answered_says_why(app):
    found = future(app, cutoff=EARLY, draws=DRAWS).horizons()
    assert [h.key for h in found] == ORDER
    assert {h.key: h.status for h in found} == {
        "action": "conditional", "period": "unavailable", "game": "supported",
        "player": "unavailable", "day": "supported", "week": "supported", "season": "supported",
        "postseason": "supported", "honours": "unavailable", "seasons": "unavailable",
        "what if": "conditional",
    }  # fmt: skip
    assert all(h.rests and h.asks for h in found)
    with pytest.raises(ValueError, match="a horizon is"):
        horizons.Horizon("x", "y", "perhaps", "", "")


def test_a_day_s_chances_are_the_ones_every_page_shows(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    day = first_day(f)
    games = f.day(day)
    assert games and [g["starts"] for g in games] == sorted(g["starts"] for g in games)
    s = app.select({"cutoff": EARLY, "draws": DRAWS, "date": day.isoformat()})
    shown = {g["id"]: g["odds"] for g in app.answer("today", s)["data"]["games"]}
    for g in games:
        law = f.future.plan.ends(g["id"])
        assert g["chance"] == shown[g["id"]] and g["chance"]["home"] == law.wins()
        # The simulated seasons are played by the same law, so they differ by their error.
        assert abs(g["seasons"]["home"] - law.wins()) <= 4 * g["seasons"]["error"]
        m = g["margin"]
        assert m["low"] <= m["middle"] <= m["high"]
        assert m["mean"] == pytest.approx(float(law.margin @ law.chance))
        inside = (law.margin >= m["low"]) & (law.margin <= m["high"])
        assert law.chance[inside].sum() >= 0.8 - 1e-12
        # The range is no wider than it needs to be at either end.
        assert law.chance[law.margin < m["low"]].sum() < 0.1 + 1e-12
        assert law.chance[law.margin > m["high"]].sum() < 0.1 + 1e-12
        assert g["score"] is None  # Possessions tell the margin alone.


def test_a_week_is_counted_in_the_seasons_the_table_is(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    for row in f.week():
        wins, team = row["wins"], row["team"]
        assert row["over"] == 0 and row["apart"] == [] and len(row["ids"]) == row["games"]
        assert sum(wins["chances"]) == pytest.approx(1)
        assert wins["mean"] == pytest.approx(
            sum(v * p for v, p in zip(wins["values"], wins["chances"], strict=True))
        )
        if wins["values"][-1] == row["games"]:
            assert wins["chances"][-1] == pytest.approx(row["all"]["chance"])
        if wins["values"][0] == 0:
            assert wins["chances"][0] == pytest.approx(row["none"]["chance"])
        # The week's next games are a run's, and the run has the same chance.
        run = f.streak(team, row["games"])
        assert run["games"] == row["ids"] and run["chance"] == row["none"]["chance"]
        # In the same seasons as the table: the week known, the season is the rest of them.
        every = horizons._all([f.wins(id, team) for id in row["ids"]])
        many = f.team(team).wins >= 6
        if f.probability(every) > 0:
            assert f.given(every).probability(many) == pytest.approx(
                f.probability(every & many) / f.probability(every)
            )


def test_what_is_put_in_is_certain_in_the_day_and_the_week_alike(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    row = f.week()[0]
    team, game = row["team"], row["ids"][0]
    put = future(app, cutoff=EARLY, draws=DRAWS, scenario={"force": {game: {"winner": team}}})
    again = next(r for r in put.week() if r["team"] == team)
    # Still a game to come, and one it wins in every season.
    assert (again["over"], again["won"], again["games"]) == (0, 0, row["games"])
    assert again["none"]["chance"] == 0 and again["wins"]["values"][0] >= 1
    rest = horizons._all([put.wins(id, team) for id in row["ids"][1:]])
    assert again["all"]["chance"] == pytest.approx(put.probability(rest))
    f_ = put.season.fixture(game)
    shown = next(g for g in put.day(f_.starts.astimezone(put.zone).date()) if g["id"] == game)
    side = "home" if f_.home == team else "away"
    assert shown["put"] == {"winner": team} and shown["chance"][side] == pytest.approx(1)
    assert shown["seasons"]["home"] == (1 if side == "home" else 0)
    # And the same scenario through the selection is the same forecast.
    assert put.to_dict() == future(app, put.selection.to_dict()).to_dict()


def test_the_same_selection_is_the_same_forecast_everywhere(app, place):
    s = app.select({"cutoff": EARLY, "draws": DRAWS})
    mine = json.loads(json.dumps(future(app, s).to_dict(), allow_nan=False))
    assert mine["selection"] == s.id and mine["simulation"] == app.world(s).future.id
    assert app.answer("forecast", s)["data"] == mine
    status, _, text = respond(app, "/api/forecast", {"s": json.dumps(s.to_dict())})
    assert status == 200 and json.loads(text)["data"] == mine
    # Another application of the same place says the same.
    other = json.loads(json.dumps(future(Application([place]), s.to_dict()).to_dict()))
    assert other == mine
    status, _, text = respond(app, "/api/forecast", {"s": json.dumps(s.to_dict()), "days": "3"})
    assert status == 200 and json.loads(text)["data"]["week"]["days"] == 3
    for days in ("x", "0"):
        status, _, text = respond(
            app, "/api/forecast", {"s": json.dumps(s.to_dict()), "days": days}
        )
        assert status == 422, text


def test_what_may_come_next_adds_up_to_where_the_game_stands(app):
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    told = f.next(GAME)
    assert told["ways"] and sum(w["chance"] for w in told["ways"]) == pytest.approx(1)
    # Weighted by their chances, the chances after each come to the chance before.
    assert sum(w["chance"] * w["wins"] for w in told["ways"]) == pytest.approx(told["wins"])
    assert 0 < told["wins"] < 1 and told["stood"]["period"] >= 1
    settled = next(x.id for x in f.world.season.fixtures if x.status == "settled")
    with pytest.raises(Unsupported, match="not under way"):
        f.next(settled)


def unsaid(told):
    """The same without who has the ball, as most sources leave it."""
    if isinstance(told, dict):
        return {k: unsaid(v) for k, v in told.items() if k != "possession"}
    return [unsaid(x) for x in told] if isinstance(told, list) else told


def test_who_has_the_ball_is_read_from_the_plays_where_the_source_does_not_say(place, tmp_path):
    path = tmp_path / "unsaid.sqlite"
    (source,) = place.open().sources
    with Ledger(path) as ledger:
        held = source.ledger.view(source.scope, mode=source.mode).changes(place.end)
        ledger.append([Fact.from_dict(unsaid(f.to_dict())) for f in held], provenance={})
    less = replace(place, open=lambda: Records(place.records.competition, [
        replace(place.open().sources[0], ledger=Ledger(path))]))  # fmt: skip
    app, known = Application([less]), 0
    begun = less.read(instant(NIGHT)).season.fixture(GAME).starts
    for minutes in range(5, 100, 6):
        at = begun + timedelta(minutes=minutes)
        f = future(app, cutoff=stamp(at), draws=50)
        if f.season.fixture(GAME).status != "in_progress":
            continue
        told = f.next(GAME)
        # The seasons play the game on from the same chance, and its page tells it.
        assert told["wins"] == pytest.approx(f.future.plan.live[GAME].wins(), abs=1e-12)
        shown = app.answer("game", f.selection, id=GAME)["data"]
        assert shown["chance"] == told["wins"] == pytest.approx(shown["curve"][-1][1], abs=1e-12)
        side = told["stood"]["ball"]
        said = {w["way"] for w in told["ways"]}
        if told["stood"]["clock"] == 0:
            assert said == {"a period starts"} or said == {"the game ends"}
        elif side is None:
            assert not any(x.endswith(("two", "miss")) for x in said)
        else:  # What may come next is of the side that has it.
            assert f"{side} two" in said and f"{side} miss" in said
            known += 1
    assert known >= 5


def test_with_no_seasons_every_horizon_resting_on_them_says_so(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    f.world = replace(f.world, before=None, after=None, refused="the records could not be read")
    found = {h.key: h for h in f.horizons()}
    for key in ("action", "game", "day", "week", "season", "postseason", "what if"):
        assert found[key].status == "unavailable"
        assert found[key].rests.endswith("the records could not be read")
    assert found["period"].rests == future(app, cutoff=EARLY, draws=DRAWS).horizons()[1].rests
    body = f.to_dict()
    assert body["why"] == "the records could not be read" and body["games"] is None


def test_a_run_needs_as_many_games_as_it_names(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    with pytest.raises(Unsupported, match="still to come, not 999"):
        f.streak("corran", 999)
    with pytest.raises(ValueError, match="games it wins or games it loses"):
        f.streak("corran", 3, "draws")
    with pytest.raises(ValueError, match="days is a whole number"):
        f.week(days=0)
    with pytest.raises(ValueError, match="not both"):
        future(app, app.select({"cutoff": EARLY}), draws=DRAWS)
    wins, loses = f.streak("corran", 2, "wins"), f.streak("corran", 2)
    assert wins["games"] == loses["games"] and wins["chance"] + loses["chance"] <= 1


@pytest.mark.parametrize("days", [1, 3, 7])
def test_a_week_holds_the_days_it_names_and_no_others(app, days):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    start = first_day(f)
    found = {r["team"]: r["ids"] for r in f.week(start, days)}
    end = start + timedelta(days=days)
    for team in f.season.competition.ids:
        right = [x.id for x in sorted(f.season.fixtures, key=lambda x: (x.starts, x.id))
                 if team in x.sides and start <= x.starts.astimezone(f.zone).date() < end]  # fmt: skip
        assert found.get(team, []) == right
    # A day's games are those of a week of one day.
    assert sorted(g["id"] for g in f.day(start)) == sorted({i for r in f.week(start, 1)
                                                           for i in r["ids"]})  # fmt: skip


@pytest.fixture(scope="module")
def soccer(tmp_path_factory):
    from statseye.engine.season.places import exhibit

    return Application([exhibit(tmp_path_factory.mktemp("soccer") / "soccer.sqlite", "soccer")])


def test_a_week_already_begun_counts_what_is_over_as_it_went(soccer):
    place = next(iter(soccer.places.values()))
    cutoff = place.start + (place.end - place.start) / 2
    f = future(soccer, cutoff=cutoff.isoformat(), draws=DRAWS)
    found = {h.key: h for h in f.horizons()}
    assert (
        found["postseason"].status == "unavailable" and "no knockout" in found["postseason"].rests
    )
    start = f.season.cutoff.astimezone(f.zone).date() - timedelta(days=7)
    rows, begun = f.week(start, 14), 0
    for row in rows:
        team, games = row["team"], [f.season.fixture(id) for id in row["ids"]]
        over = [g for g in games if g.result is not None]
        won = sum(g.result.winner == (1 if g.home == team else -1) for g in over)
        assert (row["over"], row["won"]) == (len(over), won)
        ahead = [g for g in games if g.result is None]
        if not ahead:
            assert row["wins"] is None and row["all"] is None
            continue
        begun += bool(over)
        rest = f.mean(f._wins(team, ahead)).value
        assert row["wins"]["mean"] == pytest.approx(won + rest)
        assert row["wins"]["values"][0] >= won
        # Winning none of them is not losing all of them: a game may be drawn.
        lost = f.probability(horizons._all([f._loses(g.id, team) for g in ahead]))
        assert row["none"]["chance"] >= lost - 1e-12
    assert begun and any(r["none"]["chance"] > f.probability(horizons._all(
        [f._loses(id, r["team"]) for id in r["ids"] if f.season.fixture(id).result is None]))
        for r in rows if r["wins"])  # fmt: skip


def test_the_next_action_starts_from_the_chance_the_game_page_shows(app):
    s = app.select({"cutoff": NIGHT, "draws": DRAWS})
    told = future(app, s).next(GAME)
    curve = app.answer("game", s, id=GAME)["data"]["curve"]
    assert told["wins"] == pytest.approx(curve[-1][1], abs=1e-6)
    early = future(app, cutoff=EARLY, draws=DRAWS)
    later = next(x.id for x in early.season.fixtures if x.result is None)
    assert early.season.fixture(later).status not in ("in_progress", "settled")
    with pytest.raises(Unsupported, match="not under way"):
        early.next(later)


def test_at_each_period_s_start_the_next_action_starts_where_the_game_page_is(app, place):
    from statseye.core import stamp
    from statseye.engine.grammar import current

    s = app.select({"cutoff": NIGHT, "draws": DRAWS})
    actions = current(place.versions(app.world(s).reading, GAME))
    opened = [a for a in actions if a.kind == "period_start" and a.period > 1]
    assert opened
    for a in opened[:2]:
        then = app.select({"cutoff": stamp(a.available_at), "draws": DRAWS})
        told = future(app, then).next(GAME)
        curve = app.answer("game", then, id=GAME)["data"]["curve"]
        assert told["wins"] == pytest.approx(curve[-1][1], abs=1e-6)


def test_a_player_out_is_refused_by_chances_that_cannot_count_one(app):
    """The chances here are of teams. One that cannot say what an absence does must say so,
    even for a pairing whose law was already worked out without it."""
    f = future(app, cutoff=EARLY, draws=DRAWS)
    team = f.week()[0]["team"]
    assert f.future.plan.ends(f.week()[0]["ids"][0])  # The pairing's law is worked out.
    out = {"out": {"corran-1": {"team": team, "games": 3}}}
    put = future(app, cutoff=EARLY, draws=DRAWS, scenario=out)
    assert "does not say what a game is without corran-1" in (put.world.clash or "")
    assert {h.key: h.status for h in put.horizons()}["what if"] == "unavailable"
    with pytest.raises(Unsupported, match="does not say what a game is without"):
        put.day()
    with pytest.raises(Unsupported, match="does not say what a game is without corran-1"):
        f.ask(f"chance of champion({team}) if out(corran-1, {team}, 3)")


def test_the_command_prints_the_forecast_the_page_shows(app, capsys):
    from statseye.engine.season.__main__ import main

    s = app.select({"cutoff": EARLY, "draws": DRAWS})
    day = first_day(future(app, s)).isoformat()
    args = ["app", "--sport", "basketball", "--view", "forecast", "--select",
            json.dumps(s.to_dict()), "--with", f"day={day}", "--with", "days=3"]  # fmt: skip
    assert main(args) == 0
    told = json.loads(capsys.readouterr().out)
    assert told == json.loads(json.dumps(app.answer("forecast", s, day=day, days=3)))
    assert told["data"]["day"] == day and told["data"]["games"]


# What is put in, and the next action.


@pytest.mark.parametrize("n", [80, 40])
def test_a_turned_possession_goes_on_from_its_other_end(app, n):
    s = app.select({"cutoff": NIGHT, "draws": DRAWS})
    turn = app._turned(app.place(s), app.world(s).season.cutoff, GAME, n)
    for way in list(turn.ways)[:3]:
        f = future(
            app, cutoff=NIGHT, draws=DRAWS, turned={"game": GAME, "possession": n, "way": way}
        )
        told, shown = f.next(GAME), next(g for g in f.day() if g["id"] == GAME)
        assert told["turned"] == {"game": GAME, "possession": n, "way": way}
        # The game as the day shows it after that end, and every way on from it adds up to that.
        assert told["wins"] == pytest.approx(shown["chance"]["home"], abs=1e-12)
        assert sum(w["chance"] for w in told["ways"]) == pytest.approx(1)
        assert sum(w["chance"] * w["wins"] for w in told["ways"]) == pytest.approx(told["wins"])
    # Without the turn, it goes on from the game as it was told.
    assert future(app, cutoff=NIGHT, draws=DRAWS).next(GAME)["turned"] is None


def test_what_decides_or_changes_a_game_is_not_played_on(app):
    clash = future(app, cutoff=NIGHT, draws=DRAWS,
                   scenario={"force": {GAME: {"winner": "nobody-at-all"}}})  # fmt: skip
    assert clash.world.clash
    assert {h.key: h.status for h in clash.horizons()}["action"] == "unavailable"
    with pytest.raises(Unsupported):
        clash.next(GAME)
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    home = f.season.fixture(GAME).home
    for put, why in (({"force": {GAME: {"winner": home}}}, "decides how"),
                     ({"cancel": [GAME]}, "decides how")):  # fmt: skip
        try:
            changed = future(app, cutoff=NIGHT, draws=DRAWS, scenario=put)
        except (Unsupported, ValueError):
            continue
        with pytest.raises(Unsupported, match=why):
            changed.next(GAME)
    # A game the scenario leaves alone goes on as it was told.
    other = "2-3-game-2"
    leave = future(app, cutoff=NIGHT, draws=DRAWS,
                   scenario={"force": {other: {"winner": f.season.fixture(other).home}}})  # fmt: skip
    assert leave.next(GAME)["wins"] == f.next(GAME)["wins"]


# Games of later rounds.


def test_a_listed_game_of_a_later_round_is_counted_in_the_seasons(app):
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    day = f.season.fixture(GAME).starts.astimezone(f.zone).date()
    shown = {g["id"]: g for g in f.day(day)}
    for row in f.week(day, 1):
        assert row["apart"] == [] and row["why"] is None and row["contingent"] == []
        (id,) = row["ids"]
        g, team = shown[id], row["team"]
        assert g["seasons"]["plays"] == 1
        # Under way: the seasons play it by its live law, so they differ by their error alone.
        assert abs(g["seasons"]["home"] - g["chance"]["home"]) <= 4 * g["seasons"]["error"]
        won = f.probability(f.wins(id, team))
        assert row["wins"]["mean"] == pytest.approx(won)
        assert row["all"]["chance"] == pytest.approx(won)
        assert row["none"]["chance"] == pytest.approx(1 - won)
        assert f.streak(team, 1)["chance"] == pytest.approx(1 - won)
        # The same seasons decide the game and the title.
        title = f.team(team).champion
        both = f.probability(f.wins(id, team) & title)
        assert both <= min(won, f.probability(title)) + 1e-12
        assert f.given(f.wins(id, team)).probability(title) == pytest.approx(both / won)


def test_a_game_played_only_if_needed_counts_only_where_it_is(app):
    from dataclasses import replace as changed

    s = app.world(app.select({"cutoff": "2026-11-17T12:00:00Z", "draws": DRAWS})).season
    two = s.fixture(GAME)
    assert two.status == "upcoming"
    three = changed(two, id="1-4-game-3", starts=two.starts + timedelta(days=2))
    season = changed(s, fixtures=(*s.fixtures, three))
    provider = app.place(app.select({"draws": DRAWS})).chances(season)
    seasons = season.simulate(4_000, seed=7, provider=provider)
    plays = seasons.plays_fixture(three.id)
    p = seasons.probability(plays)
    # Best of three: the third is played where the first two were split, and not always.
    assert 0 < p < 1
    first = s.fixture("1-4-game-1")
    split = seasons.wins_fixture(GAME, first.result.winner == 1 and first.away or first.home)
    assert seasons.probability(plays) == pytest.approx(seasons.probability(split))
    # Whoever wins the third wins the tie, and plays in the final.
    final = list(seasons.bracket.rounds)[-1]
    for team in three.sides:
        won = seasons.wins_fixture(three.id, team)
        assert seasons.probability(won & ~seasons.team(team).reaches(final)) == 0
    # It is won only where it is played.
    either = seasons.wins_fixture(three.id, three.home) | seasons.wins_fixture(three.id, three.away)
    assert seasons.probability(either) == pytest.approx(p)


def test_the_forecast_day_moves_and_what_is_known_does_not(app):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    day = first_day(f)
    for later in (day, day + timedelta(days=1), day + timedelta(days=9)):
        g = future(app, cutoff=EARLY, draws=DRAWS, date=later.isoformat())
        assert g.selection.cutoff == f.selection.cutoff
        assert g.future.id == f.future.id
        assert g.day() == f.day(later)
    # Across the competition's own midnight: what was known by 23:30 there, for the next day.
    late = "2026-11-04T04:30:00Z"  # 23:30 in New York
    h = future(app, cutoff=late, draws=DRAWS, date="2026-11-04")
    assert h.selection.cutoff.isoformat().startswith("2026-11-04T04:30")
    assert h.to_dict()["day"] == "2026-11-04"
    assert {g["id"] for g in h.day()} == {
        x.id for x in h.season.fixtures
        if x.starts and x.starts.astimezone(h.zone).date().isoformat() == "2026-11-04"
    }  # fmt: skip


# The page.


def _page(body: str, payload, folder, final=None, together=None, more=()) -> object:
    """Run the page's own navigation and Ahead code on stubs, with Node or macOS's own engine."""
    import re
    import shutil
    import subprocess

    from statseye.engine.season import server

    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")

    def part(a, b):
        i = html.index(a)
        return html[i : html.index(b, i)]

    code = (part("const PARTS=", "function force(") + part("const inZone=", "const bad=")
            + part("function paintHead()", "function ofSelection()")
            + part("async function ahead()", "// Research.") + "".join(part(*m) for m in more))  # fmt: skip
    stubs = """
const location={hash:''},D={zone:"America/New_York"};
if(typeof URLSearchParams==="undefined")globalThis.URLSearchParams=class{
 constructor(t){this.m=new Map();for(const kv of (t||"").split("&"))if(kv){const i=kv.indexOf("=");
  this.m.set(decodeURIComponent(i<0?kv:kv.slice(0,i)),decodeURIComponent(i<0?"":kv.slice(i+1).split("+").join(" ")))}}
 get(k){return this.m.has(k)?this.m.get(k):null}set(k,v){this.m.set(k,String(v))}
 toString(){return [...this.m].map(([k,v])=>encodeURIComponent(k)+"="+encodeURIComponent(v)).join("&")}};
let nextDay,weekly;
function el(tag,opts,...kids){if(opts&&opts['aria-label']==='The next day with games')nextDay=opts.on.click;return kids}
const head={replaceChildren(){}},pick=()=>null,button=()=>null,note=x=>x,plural=(n,one)=>`${n} ${one}${n===1?"":"s"}`;
let SECTIONS=[];const section=(t,x,...k)=>{SECTIONS.push(t);return [t,x,...k]},card=(...k)=>k,cells=x=>x,link=x=>x,cap=x=>x,name=x=>x,gameLink=x=>x;
const num=(n,d)=>n.toFixed(d),pct=n=>String(n*100)+'%';
function table(labels,rows){if(labels.includes('Wins expected'))weekly=rows;return rows}
"""
    final = final or {"table": {"status": "unavailable", "why": "none"},
                      "postseason": {"status": "unavailable", "why": "none"}}  # fmt: skip
    together = together or {"status": "unavailable", "why": "none"}
    source = (stubs + f"const payload={json.dumps(payload)},final={json.dumps(final)},"
              f"together={json.dumps(together)};function view(name){{return name==='final'?final"
              ":name==='together'?together:payload}" + code + body)  # fmt: skip
    file = folder / "run.js"
    if shutil.which("node"):
        file.write_text(f"(async()=>{{{source}}})().then(x=>process.stdout.write(String(x)))")
        command = ["node", str(file)]
    elif shutil.which("osascript"):
        plain = re.sub(r"\basync |\bawait ", "", source)  # It waits for nothing.
        file.write_text(f"(()=>{{{plain}}})()")
        command = ["osascript", "-l", "JavaScript", str(file)]
    else:
        pytest.skip("nothing here runs JavaScript")
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip())


def test_the_page_moves_the_forecast_day_and_keeps_what_was_known(app, tmp_path):
    f = future(app, cutoff=EARLY, draws=DRAWS)
    target = first_day(f).isoformat()
    sent = _page("""
here.part="ahead";here.sel=payload.sel;ENV={selection:payload.sel};
SHELL={places:[],days:[[payload.day]],start:payload.sel.date,end:payload.day};
paintHead();nextDay();return JSON.stringify(read().sel);""",
                 {"sel": f.selection.to_dict(), "day": target}, tmp_path)  # fmt: skip
    got = future(app, sent)
    assert got.selection.date.isoformat() == target
    assert (got.selection.cutoff, got.future.id) == (f.selection.cutoff, f.future.id)
    assert got.day() == f.day(target) and all(g["chance"] for g in got.day())
    # Elsewhere a day is still what was known when it was over.
    back = _page("""
here.part="today";here.sel=payload.sel;ENV={selection:payload.sel};
SHELL={places:[],days:[[payload.day]],start:payload.sel.date,end:payload.day};
paintHead();nextDay();return JSON.stringify(read().sel);""",
                 {"sel": f.selection.to_dict(), "day": target}, tmp_path)  # fmt: skip
    assert back["date"] == target and not back.get("cutoff")


def test_the_page_never_shows_a_game_not_counted_as_none_won(app, tmp_path):
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    body = f.to_dict(f.selection.date, 1)
    # A game the seasons do not play, as one whose start has passed unheard of would be.
    row = body["week"]["teams"][0]
    row.update(apart=row["ids"], why="not played", wins=None, all=None, none=None)
    shown = _page("await ahead();return JSON.stringify(weekly);", body, tmp_path)
    assert shown[0][4] == "0 + 1 game not counted" and shown[0][5:] == ["Not counted"] * 2
    assert all("None left" not in r[5:] for r in shown)


def test_a_week_and_a_run_with_a_game_played_only_if_needed(app):
    from dataclasses import replace as changed

    f = future(app, cutoff="2026-11-17T12:00:00Z", draws=DRAWS)
    s, two = f.season, f.season.fixture(GAME)
    three = changed(two, id="1-4-game-3", starts=two.starts + timedelta(days=1))
    season = changed(s, fixtures=(*s.fixtures, three))
    seasons = season.simulate(DRAWS, seed=7, provider=f.place.chances(season))
    f.world = changed(f.world, before=seasons, after=seasons)
    day = two.starts.astimezone(f.zone).date()
    # The side that won the first: winning the second, it needs no third.
    one = s.fixture("1-4-game-1")
    team = one.home if one.result.winner == 1 else one.away
    row = next(r for r in f.week(day, 2) if r["team"] == team)
    assert row["ids"] == [GAME, three.id] and row["contingent"] == [three.id]
    plays = seasons.plays_fixture(three.id)
    win2, win3 = f.wins(GAME, team), f.wins(three.id, team)
    assert f.probability(win2 & ~plays) > 0
    assert row["all"]["chance"] == pytest.approx(f.probability(win2 & (win3 | ~plays)))
    assert row["none"]["chance"] == pytest.approx(f.probability(~win2 & ~win3))
    shown = next(g for g in f.day(three.starts.astimezone(f.zone).date()) if g["id"] == three.id)
    p = f.probability(plays)
    assert shown["seasons"]["plays"] == pytest.approx(p) and 0 < p < 1
    assert shown["seasons"]["home"] == pytest.approx(
        f.probability(f.wins(three.id, three.home) & plays) / p
    )
    with pytest.raises(Unsupported, match="may not be played"):
        f.streak(team, 2)
    assert f.streak(team, 1)["games"] == [GAME]
    # A game of the table already over is no game still to come.
    over = next(x.id for x in s.fixtures if x.stage == "regular")
    with pytest.raises(Unsupported, match="not a game still to come"):
        seasons.plays_fixture(over)
    with pytest.raises(Unsupported, match="neither a game still to come"):
        seasons.wins_fixture(over, s.fixture(over).home)


def test_what_was_put_in_elsewhere_that_does_not_hold_stops_the_next_action_too(app):
    other = "2-3-game-2"
    f = future(app, cutoff=NIGHT, draws=DRAWS, scenario={"force": {other: {"winner": "nobody"}}})
    assert f.world.clash
    with pytest.raises(Unsupported, match="does not hold"):
        f.next(GAME)
