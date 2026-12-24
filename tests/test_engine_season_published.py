"""What a watch published, opened exactly as it was kept, and the same made again apart from it."""

import gc
import json
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_current import DRAWS, HOUR, MIN, SIX, _bytes, _opener, _watch, night
from test_engine_season_edition import _script
from test_engine_season_frozen import made
from test_engine_season_watched import noon

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import published as module
from statseye.engine.season.application import Application
from statseye.engine.season.current import Watched
from statseye.engine.season.edition import changes
from statseye.engine.season.frozen import Frozen
from statseye.engine.season.places import invented
from statseye.engine.season.published import latest
from statseye.engine.season.server import respond

__all__ = ["night", "noon"]  # Used by name, as fixtures.


@pytest.fixture(scope="module")
def opened(night, tmp_path_factory):
    """The night's folder, opened by an application that knows nothing of the watch but it."""
    folder = night["top"] / "watch"
    place = _opener(latest(folder, tmp_path_factory.mktemp("opened") / "pin"))
    return Application([place], patience=None, watch=folder, opener=_opener)


def _published(app, **asked):
    return app.answer("published", app.select({"draws": DRAWS}), **asked)["data"]


def _again(app, **asked):
    return app.answer("again", app.select({"draws": DRAWS}), **asked)["data"]


# As it was published.


def test_every_prediction_opens_exactly_as_it_was_kept(night, opened):
    watch = night["watch"]
    all_ = watch.made()
    for r in all_:
        d = _published(opened, at=r["available"])
        assert d["why"] is None and d["as_of"] == r["available"]
        for name in ("tonight", "tomorrow"):
            id = r["answers"][name]["edition"]
            assert d[name] == watch.store.read("basketball", "four", id)
            assert d[name]["id"] == id
        p = d["prediction"]
        assert (p["name"], p["available"], p["cutoff"], p["watermarks"], p["because"], p["code"]) == (
            r["name"], r["available"], r["inputs"]["cutoff"], r["inputs"]["watermarks"],
            r["because"], r["code"])  # fmt: skip
        assert (p["draws"], p["seed"], p["replay"]) == (DRAWS, watch.seed, True)
        # Whether it stood, and why not, is the watch's own word at that time.
        assert d["answers"] == json.loads(json.dumps(watch.status(r["available"])["answers"]))
        assert (p["proved"], p["uncertain"]) == (True, None)
        # What there is to open by then, and no word of any other.
        assert [x["available"] for x in d["times"]] == [
            x["available"] for x in all_ if x["available"] <= r["available"]]  # fmt: skip
    now = opened.answer("timeline", opened.select({"draws": DRAWS}))["data"]
    assert [x["available"] for x in now["times"]] == [x["available"] for x in all_]
    assert (now["read"], now["lost"], now["unconfirmed"], now["why"]) == (
        watch.checks()[-1]["written"], [], [], None)  # fmt: skip


def test_what_stood_at_any_time_is_the_last_there_by_then_and_says_if_it_was_stale(night, opened):
    first, second = night["watch"].made()[:2]
    at = stamp(instant(second["written"]) - timedelta(seconds=1))
    d = _published(opened, at=at)
    assert (d["prediction"]["name"], d["as_of"]) == (first["name"], at)
    # An hour after the watch ended, nothing says it did but the time.
    d = _published(opened, at=stamp(instant(night["watch"].made()[-1]["written"]) + HOUR))
    assert d["answers"]["tonight"]["status"] == "stale"
    assert "not checked since" in d["answers"]["tonight"]["stale"]
    d = _published(opened)  # A replay with no clock: as of its own end.
    assert d["prediction"]["name"] == night["watch"].made()[-1]["name"]


def test_a_season_that_could_not_be_simulated_is_shown_as_the_last_that_was(night, opened):
    made_ = night["watch"].made()
    lost = next(r for r in made_ if r["answers"]["season"]["why"])
    good = made_[made_.index(lost) - 1]
    d = _published(opened, at=lost["written"])
    assert d["answers"]["season"]["status"] == "unavailable"
    assert d["tonight"]["simulation"] is None  # What was published then has none, and says why.
    s = d["season"]
    assert (s["latest"], s["available"], s["edition"]) == (
        False, good["available"], good["answers"]["season"]["edition"])  # fmt: skip
    assert s["simulation"] and s["available"] == d["answers"]["season"]["last_good"]["available"]
    assert d["since"]["why"] == lost["answers"]["season"]["why"] and d["since"]["teams"] == []
    whole = _published(opened, at=good["written"])
    assert whole["season"]["latest"]
    assert whole["season"]["simulation"] == whole["tomorrow"]["simulation"]
    assert whole["season"]["chances"] == whole["tonight"]["season"] == s["chances"]


# What moved.


def test_what_moved_is_since_the_prediction_a_day_before_day_by_day(night, opened):
    watch = night["watch"]
    made_, read = watch.made(), watch.store.read
    last = made_[-1]
    d = _published(opened, at=last["written"])["since"]
    want = instant(last["available"]) - timedelta(days=1)
    was = [
        r for r in made_ if instant(r["available"]) <= want and not r["answers"]["season"]["why"]
    ]
    was = was[-1] if was else next(r for r in made_ if not r["answers"]["season"]["why"])
    assert (d["wanted"], d["available"]) == (stamp(want), was["available"])
    assert d["seconds"] == (
        instant(last["available"]) - instant(was["available"])).total_seconds()  # fmt: skip
    # Tonight now was tomorrow then: the same day is compared, and not the same name.
    now = read("basketball", "four", last["answers"]["tonight"]["edition"])
    then = read("basketball", "four", was["answers"]["tomorrow"]["edition"])
    assert now["for"] == then["for"]
    assert d["teams"] == json.loads(json.dumps(changes(now, then)["teams"]))
    assert d["games"] == []  # The late game was not yet of that day then.
    # Both results were read since, the corrected one as it was told last.
    assert [(g["home"], g["away"]) for g in d["results"]] == [
        ("corran", "brinmouth"), ("alder-bay", "dunmere")]  # fmt: skip
    late = d["results"][1]["result"]
    assert (late["home"], late["away"]) == (97, 94)


def test_each_day_is_compared_with_the_same_day_game_by_game(night, monkeypatch):
    """Two predictions of one day: tonight with that tonight, and tomorrow with that tomorrow.
    The first is told with another chance for its first game, as nothing of it moved here. That
    game was known by its schedule's name then, and by its listing's since: it is one game."""
    watch = night["watch"]
    first, second = watch.made()[:2]
    real = module._edition

    def told(watch, r, name):
        e = json.loads(json.dumps(real(watch, r, name)))
        if r["name"] == first["name"] and name == "tonight":
            e["games"][0]["chance"]["home"] = 0.123
        return e

    monkeypatch.setattr(module, "_edition", told)
    (g,) = module._since(watch, [first, second], second, 1)["games"]
    was, now = (real(watch, r, "tonight") for r in (first, second))
    assert was["games"][0]["id"] != now["games"][0]["id"]
    assert (g["day"], g["id"], g["home"]["was"]) == (now["for"], now["games"][0]["id"], 0.123)
    assert g["home"]["now"] == now["games"][0]["chance"]["home"]


def test_of_several_there_a_day_before_the_latest_is_compared_with(night):
    """As though the first three had been there two days before the last and more."""
    watch = night["watch"]
    rows = json.loads(json.dumps(watch.made()))
    last = instant(rows[-1]["available"])
    for r, hours in zip(rows, (72, 48, 24, 23), strict=False):
        r["available"] = stamp(last - hours * HOUR)
    for back, n in ((1, 2), (2, 1), (3, 0), (4, 0)):
        found = module._since(watch, rows, rows[-1], back)
        assert found["available"] == rows[n]["available"], back
    # The latest there by then whose edition no longer reads back is passed over.
    rows[2]["answers"]["tomorrow"]["edition"] = "gone"
    assert module._since(watch, rows, rows[-1], 1)["available"] == rows[1]["available"]


def test_a_young_watch_compares_with_its_first_and_the_first_with_nothing(night, opened):
    first, second = night["watch"].made()[:2]
    d = _published(opened, at=first["written"])["since"]
    assert (d["available"], d["why"]) == (None, "no earlier prediction simulated the season")
    d = _published(opened, at=second["written"])["since"]
    assert (d["available"], d["why"], d["results"]) == (first["available"], None, [])
    assert instant(d["available"]) > instant(d["wanted"])


def test_results_are_those_read_between_the_two_and_one_never_shown_is_named_alone():
    def r(name, settled, games):
        a = {"games": {i: {"names": n} for i, n in games.items()}, "edition": name}
        return {"sport": "s", "competition": "c", "settled": settled,
                "answers": {"tonight": a, "tomorrow": {"games": {}, "edition": None}}}  # fmt: skip

    class Store:
        served = staticmethod(lambda r, name: None)
        store = property(lambda self: self)
        read = staticmethod(lambda s, c, id: {"games": [
            {"id": i, "home": "h", "away": "a", "starts": id, "result": {"home": len(id)}}
            for i in ("x", "y", "old")]})  # fmt: skip

    rows = [r("1", ["y"], {"x": ["x"], "y": ["y"]}), r("22", ["y", "x"], {"x": ["x"]}),
            r("333", ["y", "x", "new", "z"], {"old": ["old", "new"]})]  # fmt: skip
    found = module._results(Store(), rows, rows[0], rows[2])
    assert [(g["game"], g["starts"], g["result"]) for g in found] == [
        ("z", None, None), ("x", "22", {"home": 2}), ("new", "333", {"home": 3})]  # fmt: skip


# Made again.


def test_made_again_from_the_same_input_it_is_the_same_edition(night, opened):
    watch = night["watch"]
    made_ = watch.made()
    kept = [r for r in made_ if (watch.folder / "pins" / r["inputs"]["pin"]).is_dir()]
    assert kept and len(kept) < len(made_)
    for r in made_:
        for which in ("tonight", "tomorrow"):
            a = _again(opened, which=which, at=r["written"])
            assert a["same"] and a["differs"] == [] and a["why"] is None
            id = a["published"]["edition"]
            assert id == r["answers"][which]["edition"]
            # From its own copy it is the same edition whole. From a later one it says the same,
            # and only where that copy stood tells them apart.
            assert a["whole"] == (a["edition"]["id"] == id)
            assert a["whole"] or r not in kept
            was = watch.store.read("basketball", "four", id)
            for k in ("games", "season", "teams", "stakes", "upsets", "simulation", "accounted"):
                assert a["edition"][k] == was[k], k
            assert a["from"] == ("the watch's own copy" if r in kept else
                                 "this application's records")  # fmt: skip
            assert a["code"]["same"] and a["calculated"] > r["written"]


def test_made_again_otherwise_it_says_what_differs_and_is_never_the_published_one(
        night, opened, monkeypatch, tmp_path):  # fmt: skip
    """Each team's next three days, and not seven, as after the program changed."""
    last = night["watch"].made()[-1]
    app = Application(list(opened.places.values()), patience=None, watch=night["top"] / "watch",
                      opener=_opener)  # fmt: skip
    real = module.edition
    monkeypatch.setattr(module, "edition", lambda app, s, day: real(app, s, day=day, days=3))
    a = _again(app, at=last["written"])
    assert a["same"] is False and a["why"] is None
    assert a["differs"] == ["horizon", "teams"]
    assert a["edition"]["id"] != a["published"]["edition"]
    # What was published stays what is shown as published.
    d = _published(app, at=last["written"])
    assert d["tonight"]["id"] == last["answers"]["tonight"]["edition"]


def test_what_cannot_be_made_again_says_why(night, opened, tmp_path):
    made_ = night["watch"].made()
    early, last = made_[3], made_[-1]
    # An application opened early, and no way to open the watch's pins: it reaches no further.
    pin = tmp_path / "pin"
    app = Application(list(opened.places.values()), patience=None, watch=night["top"] / "watch")
    assert _again(app, at=early["written"])["from"] == "this application's records"
    shutil.copytree(night["top"] / "watch" / "pins" / last["inputs"]["pin"], pin)
    held = json.loads((pin / "pinned.json").read_text())
    (pin / "pinned.json").write_text(json.dumps(held | {"copied": early["inputs"]["cutoff"]}))
    app = Application([_opener(pin)], patience=None, watch=night["top"] / "watch")
    assert _again(app, at=early["written"])["same"]
    a = _again(app, at=last["written"])
    assert a["why"].startswith("it cannot be made again: ") and "is on record from" in a["why"]
    assert (a["same"], a["edition"], a["published"]["edition"]) == (
        None, None, last["answers"]["tonight"]["edition"])  # fmt: skip
    with pytest.raises(KeyError, match="there is no day called 'yesterday'"):
        _again(app, which="yesterday")


def test_the_players_are_told_by_game_with_when_each_is_due(noon, tmp_path):
    service, clock = noon
    g = next(x for x in service.records.read(clock.at).season.fixtures if x.id == "9006")
    frozen = Frozen([made(g, SIX)])
    w = _watch(tmp_path, clock, frozen=frozen)
    w.tick()
    place = _opener(latest(w.folder, tmp_path / "pin"))
    app = Application([place], patience=None, watch=Watched(w.folder, clock=clock), opener=_opener,
                      frozen={place.key: frozen})  # fmt: skip
    days = _published(app)["answers"]["players"]["days"]
    due = {i: x["due"] for i, x in days["tonight"]["games"].items()}
    assert due["9006"] == stamp(SIX - 30 * MIN)
    assert _again(app)["same"]
    # Made again without the players' forecasts, only they differ.
    bare = Application([place], patience=None, watch=Watched(w.folder, clock=clock), opener=_opener)
    assert _again(bare)["differs"] == ["players"]


# Where there is nothing to open.


def test_what_is_not_there_is_said_and_no_time_to_come_is_read(night, opened, noon, tmp_path):
    none = Application(list(opened.places.values()), patience=None)
    for told in (_published(none), _again(none)):
        assert told["why"] == "no watch's folder was given"
    soccer = Application([*opened.places.values(), *invented(tmp_path, ("soccer",))],
                         patience=None, watch=night["top"] / "watch")  # fmt: skip
    s = soccer.select({"sport": "soccer", "draws": DRAWS})
    for view in ("published", "again"):
        told = soccer.answer(view, s)["data"]
        assert told["why"].startswith("the watch is of basketball, four, and not of ")
    before = stamp(SIX - 1000 * HOUR)
    d = _published(opened, at=before)
    assert d["why"] == f"nothing had been predicted by {before}"
    assert d["prediction"] is None and d["times"] == []
    assert _again(opened, at=before)["why"] == d["why"]
    with pytest.raises(ValueError, match="has not come yet"):
        _published(opened, at="2999-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="a whole number of days before"):
        _published(opened, back=0)
    _, clock = noon
    new = Application(list(opened.places.values()), patience=None, watch=tmp_path / "watch")
    assert _published(new)["why"] == "the watch has predicted nothing yet"


def test_an_edition_that_no_longer_reads_back_is_not_shown(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    r = w.tick() and w.made()[-1]
    place = _opener(latest(w.folder, tmp_path / "pin"))
    app = Application([place], patience=None, watch=Watched(w.folder, clock=clock), opener=_opener)
    (path,) = (tmp_path / "watch" / "editions").rglob(f"*{r['answers']['tonight']['edition']}.json")
    path.write_text(path.read_text().replace('"draws":', '"drawn":', 1))
    d = _published(app)
    assert d["tonight"] is None and d["tomorrow"]["id"] == r["answers"]["tomorrow"]["edition"]
    assert "does not read back" in d["answers"]["tonight"]["why"] and d["season"] is None
    a = _again(app)
    # It can be made again, is named as the one published was, and is still not it read back.
    assert a["same"] and "does not read back" in a["why"] and a["differs"] == []


def test_reading_writes_nothing_where_the_watch_keeps_its_own(night, opened):
    folder = night["top"] / "watch"
    gc.collect()  # A ledger the night left open takes its side files with it when it goes.
    before = {d: _bytes(d) for d in (folder, *(x for x in folder.rglob("*") if x.is_dir()))}
    _published(opened)
    _again(opened)
    assert {d: _bytes(d) for d in (folder, *(x for x in folder.rglob("*") if x.is_dir()))} == before


def test_the_latest_pin_is_copied_whole_or_refused(night, noon, tmp_path, monkeypatch):
    folder = night["top"] / "watch"
    last = night["watch"].made()[-1]
    into = latest(folder, tmp_path / "one")
    assert json.loads((into / "pinned.json").read_text()) == json.loads(
        (folder / "pins" / last["inputs"]["pin"] / "pinned.json").read_text())  # fmt: skip
    with pytest.raises(ValueError, match="is no watch's folder"):
        latest(tmp_path / "live", tmp_path / "two")
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    (pin,) = (w.folder / "pins").iterdir()
    real = shutil.copytree

    def pruned(source, target, *more, **how):
        into = real(source, target, *more, **how)
        (Path(target) / "pinned.json").unlink(missing_ok=True)
        return into

    monkeypatch.setattr(module.shutil, "copytree", pruned)
    with pytest.raises(Unsupported, match="keeps no pin to read the season from"):
        latest(w.folder, tmp_path / "three")
    assert not (tmp_path / "three").exists()
    monkeypatch.undo()
    (pin / "pinned.json").unlink()
    with pytest.raises(Unsupported, match="keeps no pin to read the season from"):
        latest(w.folder, tmp_path / "three")


# The same everywhere.


def test_it_is_the_same_by_the_server_and_the_command(night, opened, capsys, monkeypatch):
    from statseye.engine.season import recorded
    from statseye.engine.season.__main__ import main

    monkeypatch.setattr(recorded, "nba", lambda into, data, forecast="doubted": _opener(into))
    at = night["watch"].made()[5]["written"]
    s = opened.select({"draws": DRAWS})
    for view, asked in (("published", {"at": at, "back": 2}), ("again", {"at": at,
                                                                        "which": "tomorrow"})):  # fmt: skip
        once = opened.answer(view, s, **asked)["data"]
        code, _, text = respond(opened, f"/api/{view}", {
            "s": json.dumps(s.to_dict()), **{k: str(v) for k, v in asked.items()}})  # fmt: skip
        assert (code, json.loads(text)["data"]) == (200, once)
        command = ["app", "--watch", str(night["top"] / "watch"), "--view", view, "--select",
                   json.dumps({"draws": DRAWS})]  # fmt: skip
        assert main([*command, *(x for k, v in asked.items() for x in ("--with", f"{k}={v}"))]) == 0
        printed = json.loads(capsys.readouterr().out)["data"]
        assert printed | {"calculated": None} == once | {"calculated": None}
    assert main(["app", "--watch", "x", "--nba", "2026"]) == 2
    assert "give one of --nba, --night, --recorded, --watch and --sport" in capsys.readouterr().err


CALM = {"data": {"why": None, "unusual": [], "was": {"published": "2026-11-04T11:00:00Z"}}}


def _page(payload, again, folder, here=None, insight=CALM, **now):
    """What the page's Published part says of it, on stubs, with ``now`` in its timeline."""
    shown = _drawn(payload, again, folder, here, insight, **now)
    return shown["text"], shown["asked"]


def _drawn(payload, again, folder, here=None, insight=CALM, **now):
    """The same, with where each of its buttons, links and choices goes."""
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("const lasts=")
    code = html[i : html.index("// Research.", i)]
    stubs = """
const asked=[];let here=HERE;
function el(tag,opts,...kids){return {tag,opts,kids:kids.flat(9),replaceChildren(...k){this.kids=k},set textContent(t){this.kids=[t]}}}
const got=[],get=(path,more,say)=>{got.push([path,more]);say("at work");
 return {then(f){if(!insight.refused)f(insight);return {catch(g){insight.refused&&g(insight)}}}}};
const text=n=>n==null||n===false?"":typeof n!=="object"?String(n):(n.kids||[]).map(text).join(" ");
const section=(t,x,...k)=>({kids:["# "+t,x,...k].flat(9)}),card=(...k)=>({kids:k.flat(9)}),note=t=>t;
const table=(h,r)=>({kids:[...h,...r]}),cells=x=>({kids:["|",...x]}),rows=l=>({kids:l.flat()});
const name=t=>t?`<${t}>`:"None",cap=t=>t&&t[0].toUpperCase()+t.slice(1),md=t=>t.slice(5,10),hm=t=>t.slice(11,16);
const pct=p=>p==null?"none":(100*p).toFixed(1)+"%",num=(v,n=1)=>v.toFixed(n),what_=w=>w;
const moved=d=>(d>0?"+":"−")+(100*Math.abs(d)).toFixed(2)+" pts",pick=(t,v,l,set)=>({kids:[t,...l.map(x=>x[1])],title:t,at:v,of:l.map(x=>x[0]),set});
const nav={};let pressing=null;function go(x){nav[pressing]=x}function load(){nav[pressing]="load"}
function press(x){if(!x||typeof x!=="object")return;if(x.tag==="button"&&!x.opts.disabled){pressing=text(x);x.opts.on.click()}
 if(x.set){nav[x.title+" is at"]=x.at;nav[x.title+" of"]=x.of;for(const v of x.of){pressing=x.title+" "+v;x.set(v)}}(x.kids||[]).forEach(press)}
const dayOf=t=>`${md(t)}, ${hm(t)}`,link=(t,x)=>{nav[t]=x;return t};
const plural=(n,w)=>`${n} ${w}${n===1?"":"s"}`;
function view(name,more){asked.push([name,more||null]);return {again,timeline}[name]||payload}
""".replace("HERE", json.dumps(here or {"pt": None, "pa": None}))
    timeline = {"times": payload["times"], "lost": [], "unconfirmed": []} | now
    source = (stubs + f"const payload={json.dumps(payload)},again={json.dumps(again)},"
              f"timeline={json.dumps(timeline)},insight={json.dumps(insight)};" + code
              + "const k=await published();"
              "k.forEach(press);return JSON.stringify({text:text({kids:k}),asked,got,nav});")  # fmt: skip
    shown = _script(source, folder)
    # Asked of the very prediction that is shown, by its name, whatever was published since.
    at = payload["prediction"] and payload["prediction"]["name"]
    assert shown["got"] in ([], [["/api/insight", {"of": "moved", "at": at}]])
    assert bool(shown["got"]) == ("# Unusual moves" in shown["text"])
    return shown


def _bound(d, folder, here=None, **now):
    """Every way on from what is shown: each is of that very prediction, by its name."""
    me, unusual = d["prediction"]["name"], {"data": CALM["data"] | {"unusual": [
        {"team": "corran", "what": "champion", "by": 0.1}]}}  # fmt: skip
    nav = _drawn(d, None, folder, here, unusual, **now)["nav"]
    assert nav["Ask this prediction"]["as"] == nav["What moved"]["as"] == me
    assert nav["Make tonight again"]["pt"] == nav["Make tomorrow again"]["pt"] == me
    (moved,) = [v for k, v in nav.items() if k.startswith("<corran> champion")]
    assert (moved["part"], moved["as"], moved["team"]) == ("insight", me, "corran")
    names = [x["name"] for x in d["times"]]
    assert (nav["Published at is at"], nav["Published at of"]) == (me, names)
    for name in names:
        assert nav[f"Published at {name}"]["pt"] == name
    k = names.index(me)
    assert nav.get("The one before", {}).get("pt") == (names[k - 1] if k else None)
    assert nav.get("The one after", {}).get("pt") == (names[k + 1] if k + 1 < len(names) else None)
    # One button alone moves on, and it says so.
    assert nav["What stands now"] == ({"pt": None, "pa": None} if here else "load")
    return nav


def test_every_way_on_is_of_the_prediction_shown_though_another_is_published(noon, tmp_path):
    """The page is open on what stands now, and the watch publishes again behind it."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    assert w.tick()["made"]
    app = Application([_opener(module.latest(w.folder, tmp_path / "copy"))], watch=w,
                      opener=_opener, patience=None)  # fmt: skip
    s = app.select({"draws": DRAWS})
    d = module.published(app, s)
    me = d["prediction"]["name"]
    nav = _bound(d, tmp_path)
    clock.at += HOUR
    assert w.tick()["made"]
    assert module.published(app, s)["prediction"]["name"] != me
    at = nav["Ask this prediction"]["as"]
    told = app.answer("ask", s, question="chance of champion(corran)", at=at)["data"]
    assert told["prediction"]["name"] == me and told["prediction"]["latest"]
    later = app.answer("ask", s, question="chance of champion(corran)", at="now")["data"]
    assert later["prediction"]["name"] != me
    assert module.published(app, s, at=nav["Make tonight again"]["pt"])["prediction"]["name"] == me
    again_ = app.answer("again", s, which="tonight", at=nav["Make tonight again"]["pt"])["data"]
    assert again_["published"]["name"] == me and again_["whole"]
    # It is gone since. What is asked of it says so, and is of no other.
    (w.folder / "made" / f"{me}.json").unlink()
    said = module.published(app, s, at=at)
    assert said["prediction"] is None and "no longer reads back as it was published" in said["why"]
    with pytest.raises(Unsupported, match=f"{me} no longer reads back as it was published"):
        app.answer("ask", s, question="chance of champion(corran)", at=at)
    with pytest.raises(Unsupported, match="no longer reads back as it was published"):
        app.answer("insight", s, of="games", at=at)


def test_two_published_at_one_time_are_opened_each_by_its_own_name(noon, tmp_path, monkeypatch):
    _, clock = noon
    w = _watch(tmp_path, clock)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", lambda told: (_ for _ in ()).throw(KeyboardInterrupt))
        w.tick()
    clock.at += HOUR
    w.tick()
    app = Application([_opener(module.latest(w.folder, tmp_path / "copy"))], watch=w,
                      opener=_opener, patience=None)  # fmt: skip
    first, second = w.made()
    assert first["available"] == second["available"]
    s = app.select({"draws": DRAWS})
    times = module.timeline(app, s)["times"]
    for r in (first, second):
        d = module.published(app, s, at=r["name"])
        nav = _drawn(d, None, tmp_path, {"pt": r["name"], "pa": None}, times=times)["nav"]
        assert nav["Published at is at"] == nav["Ask this prediction"]["as"] == r["name"]
    assert nav["The one before"]["pt"] == first["name"]


def _held(source, folder, here):
    """What the page holds on to as it asks a published prediction, on stubs."""
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    cut = lambda a, b: html[html.index(a) : html.index(b, html.index(a))]  # noqa: E731
    code = (
        cut("const ofAPrediction=", "const clean=")
        + cut("const clean=", "async function view(")
        + cut("async function view(", "// What a finished game")
        + cut("const isName=", "async function ask()")
        + cut("async function insight(", "const dayOf=")
        + cut("async function foretold(", "const picks=")
    )
    stubs = """
const URLSearchParams=function(o){this.kept={...o};this.set=(k,v)=>{this.kept[k]=String(v)};this.toString=()=>JSON.stringify(this.kept)};
const sent=[],bar=[],history={replaceState:(a,b,x)=>bar.push(x)},address=h=>"#"+h.as,wait=()=>{};
const SHELL={watched:true},BASE="";let ENV=null,turnNo=0,here=HERE,reply=null;
const md=t=>t.slice(5,10),hm=t=>t.slice(11,16),note=t=>t;
async function fetch(u){const [path,q]=[u.slice(0,u.indexOf("?")),u.slice(u.indexOf("?")+1)];sent.push([path,JSON.parse(q)]);
 return {status:200,ok:true,headers:{get:()=>"application/json"},json:()=>({data:reply})}}
""".replace("HERE", json.dumps(here))
    return _script(stubs + code + source, folder)


OLD, NEW = "20261104T170000000000Z", "20261104T180000000000Z"


@pytest.mark.parametrize("by", ["hold", "insight", "foretold"])
def test_what_is_asked_of_the_last_one_stays_with_the_one_that_answered(tmp_path, by):
    ask = {
        "hold": "reply={prediction:{name:N,available:T}};hold((await view('ask',{at:here.as})).prediction);",
        "insight": "reply={now:{name:N,published:T}};await insight('games');",
        "foretold": "reply={now:{name:N,published:T}};await foretold('predictions',{over:'week'});",
    }[by]
    one, two = (ask.replace("N,", f"'{n}',").replace(":T", f":'2026-11-04T{h}:00:00Z'")
                for n, h in ((OLD, 17), (NEW, 18)))  # fmt: skip
    end = "return JSON.stringify({as:here.as,bar,sent:sent.map(x=>x[1].at),label:heldAs(here.as)});"
    found = _held(one + two + end, tmp_path, {"as": "now", "sel": {}})
    # A second question is of the first one's prediction, though a newer one would answer "now".
    assert found == {"as": OLD, "bar": [f"#{OLD}"], "sent": ["now", OLD],
                     "label": "The prediction published 11-04, 17:00"}  # fmt: skip
    # Asked of the time that is selected, or of a time, nothing is changed.
    for at in (None, "2026-11-04T17:30:00Z", NEW):
        assert _held(one + end.replace("heldAs(here.as)", "1"), tmp_path,
                     {"as": at, "sel": {}})["as"] == at  # fmt: skip


def test_a_published_prediction_is_asked_without_what_is_put_in_here_and_that_is_said(tmp_path):
    sel = {"cutoff": "2026-11-04T17:00:00Z", "scenario": {"cancel": ["9006"]}, "turned": None}
    source = ("reply={now:null};await view('ask',{at:here.as});await view('ask',{});"
              "await insight('games');await view('published',{at:here.as});"
              "await foretold('predictions');await foretold('follow',{given:'x'});"
              "return JSON.stringify({sent,said:leftOut()});")  # fmt: skip
    found = _held(source, tmp_path, {"as": OLD, "sel": sel})
    given = [bool(json.loads(x["s"]).get("scenario")) for _, x in found["sent"]]
    assert given == [False, True, False, True, False, False]
    assert all(json.loads(x["s"])["cutoff"] == sel["cutoff"] for _, x in found["sent"])
    assert "no part of a published prediction, and is left out" in found["said"]
    for here in ({"as": None, "sel": sel}, {"as": OLD, "sel": {}}):
        assert not _held("return JSON.stringify({said:!!leftOut()});", tmp_path, here)["said"]


def test_the_page_tells_what_was_published_from_what_is_made_again(night, opened, tmp_path):
    made_ = night["watch"].made()
    last = made_[-1]
    d = _published(opened, at=last["written"])
    said, asked = _page(d, None, tmp_path)
    # No edition is calculated again unless it is asked for.
    assert asked == [["published", {}], ["timeline", None]]
    head, _, rest = said.partition("# Calculated again")
    assert "Exactly what was kept then, read back and not worked out again here." in head
    assert "This watch is a replay" in head
    for name in ("tonight", "tomorrow"):
        assert f"Edition {d[name]['id']}, as published." in head
    assert "This is not what was published: it checks it." in rest
    assert "Against what was published" not in rest
    assert "<brinmouth> at <corran>" in head and "Results read in between: " in head
    assert "<alder-bay> 97–94 <dunmere>" in head
    a = _again(opened, at=last["written"])
    here = {"pt": last["written"], "pa": "tonight"}
    said, asked = _page(d, a, tmp_path, here)
    assert asked == [["published", {"at": last["written"]}], ["timeline", None],
                     ["again", {"which": "tonight", "at": last["written"]}]]  # fmt: skip
    assert "The same edition, whole" in said.partition("# Calculated again")[2]
    said, _ = _page(d, a | {"whole": False}, tmp_path, here)
    assert "The same in everything it says. Its name differs, as it was read from a later" in said
    other = a | {
        "whole": False,
        "same": False,
        "differs": ["teams", "season"],
        "code": {"same": False},
    }
    said, _ = _page(d, other, tmp_path, here)
    assert "Not the same. It differs in: teams, season" in said
    assert "Changed since it was published" in said
    said, _ = _page(
        d, a | {"edition": None, "why": "it cannot be made again: gone"}, tmp_path, here
    )
    assert "It cannot be made again: gone." in said


def test_the_page_says_by_itself_what_moved_unusually(night, opened, tmp_path):
    d = _published(opened, at=night["watch"].made()[-1]["written"])

    def said(insight):
        found = _page(d, None, tmp_path, insight=insight)[0]
        return found.partition("# Unusual moves")[2].partition("# ")[0]

    assert "Nothing moved unusually since 11-04, 11:00." in said(CALM)
    odd = [{"team": t, "what": "wins the title", "by": by}
           for t, by in zip("abcdef", (0.2, -0.1, 0.09, 0.08, 0.07, 0.06), strict=True)]  # fmt: skip
    few = said({"data": CALM["data"] | {"unusual": odd[:2]}})
    assert "2 chances moved unusually since 11-04, 11:00:" in few
    assert "<a> wins the title, +20.00 pts" in few and "<b> wins the title, −10.00 pts" in few
    assert "more." not in few
    many = said({"data": CALM["data"] | {"unusual": odd}})
    assert "6 chances moved unusually" in many and "and 1 more." in many and "<f>" not in many
    why = said({"data": CALM["data"] | {"why": "a game was called off"}})
    assert "Which moves are unusual cannot be told: a game was called off." in why
    none = said({"refused": "no earlier prediction simulated the season"})
    assert "is not told: no earlier prediction simulated the season." in none


def test_the_page_says_what_is_stale_or_not_there_and_what_stands_in_for_it(
        night, opened, tmp_path):  # fmt: skip
    made_ = night["watch"].made()
    lost = next(r for r in made_ if r["answers"]["season"]["why"])
    d = _published(opened, at=lost["written"])
    said, _ = _page(d, None, tmp_path, {"pt": lost["written"], "pa": None})
    assert "The season | " not in said
    assert "The last that was there is from " in said and ", and is stale" in said
    assert "Not from this prediction: from the last that simulated it and still reads back" in said
    assert "As it stood then" in said
    # A reason that lists many games is cut short, and says how many more.
    many = "; ".join(f"{n}: its start has passed" for n in range(30))
    d["answers"]["tonight"]["why"] = many
    said, _ = _page(d, None, tmp_path)
    assert "0: its start has passed; 1: its start has passed; and 28 more" in said
    stale = _published(opened, at=stamp(instant(made_[-1]["written"]) + HOUR))
    said, _ = _page(stale, None, tmp_path)
    assert "Stale: " in said and "not checked since" in said
    none = _published(opened, at=stamp(SIX - 1000 * HOUR))
    said, _ = _page(none, None, tmp_path)
    assert "Nothing had been predicted by " in said and "# Tonight" not in said
    # What can no longer be opened, and what nothing proves was published, are named apart.
    said, _ = _page(stale, None, tmp_path, lost=[{"available": stamp(SIX)}],
                    unconfirmed=[{"since": stamp(SIX + HOUR)}] * 2)  # fmt: skip
    assert (
        "1 prediction no longer read back as published, and cannot be opened: 11-04, 23:00." in said
    )
    assert "2 predictions kept with nothing yet to prove it was published: 11-05, 00:00" in said
    stale["prediction"]["uncertain"] = stamp(SIX)
    for proof, word in (("confirmed", "The program stopped before it had said so"),
                        ("next check", "the next check found it there by then"),
                        (None, "When it was there is not confirmed yet")):  # fmt: skip
        stale["prediction"]["proof"] = proof
        said, _ = _page(stale, None, tmp_path)
        assert f". It may have been there from 11-04, 23:00. {word}" in said or (
            "It may have been there from 11-04, 23:00. Its receipt does not say" in said
            and word in said)  # fmt: skip


def test_the_page_says_when_each_player_forecast_is_due(noon, tmp_path):
    service, clock = noon
    g = next(x for x in service.records.read(clock.at).season.fixtures if x.id == "9006")
    frozen = Frozen([made(g, SIX)])
    w = _watch(tmp_path, clock, frozen=frozen)
    w.tick()
    place = _opener(latest(w.folder, tmp_path / "pin"))
    app = Application([place], patience=None, watch=Watched(w.folder, clock=clock), opener=_opener)
    said, _ = _page(_published(app), None, tmp_path)
    players = said.partition("# Players")[2].partition("# Calculated again")[0]
    assert "Still due At | <brinmouth> at <corran> 11-04, 22:30" in players
    assert "the next due at 11-04, 22:30" in players


def test_the_part_is_there_only_where_a_watch_is_opened(opened):
    bare = Application(list(opened.places.values()), patience=None)
    s = opened.select({"draws": DRAWS})
    assert opened.answer("shell", s)["data"]["watched"] is True
    assert bare.answer("shell", s)["data"]["watched"] is False
