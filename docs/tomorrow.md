# Tomorrow: one edition for one day

[The application](application.md) · [Every horizon from one place](horizons.md) · [What was said, and when](history.md) · [Issued on schedule](issue.md) · [Before each game](slate.md) · [Questions in words](ask.md) · [Module](../src/statseye/engine/season/edition.py) · [Tests](../tests/test_engine_season_edition.py)

An edition is the forecast of one day, made once from what was known at one time. It holds:

- every game known to start that day, each forecast or with the reason it is not
- the likeliest upsets
- what each result does to each side's season
- each team's next days and the run it is on
- how far all of it can be trusted
- what has changed since the edition before it

It is read from the same simulated seasons as every page of the application, through the [forecast](horizons.md).

```python
from statseye.engine.season.edition import Editions, edition

e = edition(app, cutoff="2026-01-15T17:00:00Z", draws=4_000, seed=42)
e["for"]          # "2026-01-16": the day after the cutoff's own, by the competition's clock
e["games"]        # every game known to start that day: forecast, or why not
e["upsets"]       # the likeliest upsets first
e["stakes"]       # the results that move a season most
e["teams"]        # each team over seven days, and its run
e["confidence"]   # what it assumes, how fresh, how much sampling error
e["changes"]      # since the edition given as previous=
Editions(folder).keep(e)   # written once, never changed, never graded
```

The same edition is printed, and kept, by

```bash
python -m statseye.engine.season app --nba 2026 --view edition --select '{"cutoff": "2026-01-15T17:00:00Z", "draws": 4000}' --editions editions --keep-edition
```

It is served at `/api/edition?s=SELECTION&day=DAY&days=N`, and shown on the application's **Tomorrow** page. Started with `--editions FOLDER`, the application compares each edition with the last one kept there before it. `/api/editions` lists those kept. The tests hold the Python answer, the API's, the command's and another application's to be the same edition.

## Four things fix it

An edition is fixed by four things, with its draws and seed, and by nothing else.

| | What it is |
|---|---|
| `as_of` | What was known: the selection's cutoff. Nothing recorded later is read. |
| `horizon` | The day it is for, by the competition's own clock, and the days its team outlook covers from that day: seven unless `days` says otherwise. |
| `scenario` | What was put in, in words. Every answer is conditional on it. |
| `questions` | Anything else asked of it, in [words](ask.md), each answered from the same seasons. |

`issued` is the same instant as `as_of`. No clock is read, so asking again gives the same edition with the same `id`. The `id` is made from the edition's contents, all but what it says of the edition before it.

The day is the day after the cutoff's own by default: what was known by the end of the 15th makes the edition for the 16th, whatever the time is in UTC. Any other day can be asked for. The day an edition is for and what it knows are apart. On the **Tomorrow** page the day controls change only the day, as on **Ahead**.

## Every game is accounted for

Every game known to start on the day is in `games`, as one of these, and none is left out to make the rest look complete.

| Kind | What it means |
|---|---|
| `forecast` | Who wins, by how much where that is told, and, where the seasons play it, how often the home side wins it there. A game under way says so, with its score. |
| `conditional` | Forecast only on an assumption, which `why` gives: it is played only if needed, who plays in it is not known yet, or its result was put in. |
| `postponed`, `cancelled` | As the sources have it, or as was put in. |
| `unsupported` | Nothing is forecast, and `why` says why: its start has passed with nothing heard, the sources disagree, the chances cover no such game, or no season could be simulated. |
| `over` | It was over by the time the edition is as of, with its result. |

`accounted` counts them. Where nothing could be simulated, every game is still there, each with that reason.

## What each result does

`stakes` takes each game whose result is not put in. For each side, and each question every chance here is followed by, it gives three chances:

- the chance now
- the chance in the seasons in which the home side wins
- the chance in the seasons in which the away side wins, and in those with a draw where there can be one

Those are the same seasons, split by how the game went. Nothing is simulated again. So the chances, weighted by how often the game goes each way, add back up to the chance now.

`swing` is the most the result can move a chance. Its sampling error adds the errors of the seasons at either end, which are apart. It is `clear` where it is more than three times that error. The edition's `stakes` lists the twelve largest of the day. A result that moves nothing, such as a team already certain of its place, is not one.

The game page's *What a game was worth* is another way to ask the same thing. It plays every season again with the result put in each way. Where each side's strength is the same in every season, the two differ by sampling error alone. Where the strengths are drawn anew for each season, a result here also says something of the strengths, as the result itself would.

## Each team

`teams` has each team with a game in the days looked at. Each row holds the forecast's own counts for those days, from `Forecast.week`, and the run the team is on:

- `way` and `games` are its last results, of one kind.
- `keeps` is the chance it is still going after every game it plays from now to the last of those days. That is winning, or losing, every one of them that is played.
- A run of draws is not followed. A run that crosses a game the seasons do not play says so instead of giving a chance.

`season` is every team's chance of the title and of the field, now. It is what the next edition is compared on.

## How far to trust it

`confidence` holds three things:

- `assumes`: what the chances rest on, with what was put in.
- `fresh`: the last record that had arrived by the time the edition is as of, and how long before that time it arrived. Also how many records there are, how many arrived or were told again in the day before, the flags of what is missing, late or disputed, and the sources.
- `simulation`: the draws, the seed, and the largest sampling error of any chance in the edition.

`graded` is false. No edition is graded against what happened, here or anywhere else.

## Kept editions

`Editions(folder)` keeps editions in a folder of their own, one file each:

```text
folder/<sport>/<competition>/<for>/<as_of>-<id>.json
```

Each file holds the edition, when it was kept and which code made it, as [`version.running()`](../src/statseye/engine/version.py) names it.

- **Written once.** An edition already kept is not written again, and a file is never changed. Two programs keeping the same edition at once leave one file, and nothing half written.
- **Refused if changed.** An edition whose contents no longer match its `id` is refused, when kept and whenever it is read. Its file must also be the one its name and times give. What it says changed since an earlier edition is left out of its `id`, so that is checked by comparing the two again. A file that fails is refused by name. Keeping the same edition over it does not write over it: the changed file stays as evidence. `Editions.read(sport, competition, id)` reads an edition by its own file alone, and the one it is compared with, so a broken file stops only what reads it. A name is only ever the 24 letters and digits of a digest, and one kept in two places is refused. `Editions.all` reads, and checks, every file.
- **Never in a ledger.** The folder is never one where records of what happened are kept, and an edition is never written into one.

When it was kept is not when it is as of. An edition kept long after its `as_of` was made later, from what had been recorded by then. It is a reconstruction, not a forecast that was issued at that time, and its file says so by the two times. `Editions.all` marks one kept more than an hour late (`edition.LATE`) as `rebuilt`.

`Editions.before(e)` is the latest edition kept before `e`, for any day, asked the same way: the same competition, what was put in, draws and seed. It is of the same forecast too. An edition made with [the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) holds one more key, `forecast`, with the name `doubted`. Those of the NBA have it since December 24, 2026. Every other edition is as it always was. The list of kept editions marks those of the other forecast and does not open them, as they would come out otherwise.

To make editions on a fixed schedule, a week ahead, the evening before, the morning of the day and before its first game, with every issue accounted for, see [Issued on schedule](issue.md).

Read together, the editions kept are a record of what was said and when: see [what was said, and when](history.md).

The Tomorrow page lists the latest twenty editions kept for its competition. Each opens again as it was asked: its own time, its own day, what was put in, its draws and its seed.

## Since the edition before

`changes(now, before)` says what moved from an earlier edition of the same competition, made by the same forecast. Two of different forecasts are refused:

- **`added` and `gone`.** Where both are for the same day, the games listed for it since, and those no longer listed.
- **`games`.** Each game in both whose kind or chance changed. A game's chance is given, not drawn, so it has no sampling error.
- **`teams`.** Each team's chance of the title and of the field, the largest change first. The two editions come from two simulations, so a change is `clear` only where it is more than three times the sampling error of the two together.

What changed is not part of an edition's `id`. Comparing with another edition changes nothing else of it.

## An example

The NBA season of 2025–26 as known on 15 January 2026 at 17:00 UTC, which is noon in New York, with 4,000 draws and seed 42, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells. The edition is for the 16th.

| Game | Home side wins | Home margin, middle and 80% range |
|---|---:|---|
| Pelicans at Pacers | 57.7% | +3 (−17 to +23) |
| Cavaliers at 76ers | 52.1% | +1 (−19 to +21) |
| Bulls at Nets | 55.4% | +3 (−18 to +22) |
| Clippers at Raptors | 50.1% | +1 (−20 to +20) |
| Timberwolves at Rockets | 45.9% | −2 (−22 to +18) |
| Wizards at Kings | 58.3% | +4 (−17 to +24) |

All six are forecast.

- **Upsets.** The likeliest is the Clippers winning in Toronto, at 49.9%, then Cleveland in Philadelphia, at 47.9%.
- **Stakes.** The largest is Philadelphia's chance of reaching the first round. It is 5.4 points higher in the seasons where it beats Cleveland than in those where it loses, ± 1.0.
- **Runs.** Denver had won three in a row. It keeps that run through the 22nd, four games, in 20.1% of the seasons.
- **Freshness.** The last record had arrived at 15:30 UTC, an hour and a half before the edition is as of.

Compared with the edition of the day before:

- Cleveland's chance of reaching the first round rose from 80.2% to 93.6%.
- Philadelphia's fell from 97.5% to 90.0%.

Cleveland had won in Philadelphia 133–107 that night.

None of this is a claim that these chances are right. They are the supplied chances of the archive's place, played through the season's rules, and none of them has been graded.

## How long it takes

On the same archive, cutoff, draws and forecast, with the full test suite running on the same machine:

| Step | Seconds |
|---|---:|
| Simulate the selection: the first time, and again with the laws of its games kept | 8.4, then 0.52 |
| The edition on top of it | 0.026 to 0.043 |
| One question in words besides, the first time | 7.7 to 8.4 |

A question is answered as the Ask page answers it. The first time, that reads the season's book and history, which takes far longer than the edition.

## What is not claimed

- That any chance in an edition is right. None is graded here, and none will be until a study is written for it under the [decision record](../research/decisions.md).
- That an edition kept later than its `as_of` was issued then. It was made from what had been recorded by the time it was kept.
- That a player is projected. No player is played in these seasons, so `players` says why for every game.
- That the stakes are what a result causes. They are what the seasons show when the game goes each way.
- That a change from one edition to the next is news. Where it is not clear of sampling error, it may be the draws alone.
