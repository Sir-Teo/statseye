# The same questions of every sport

[A season gone by](travel.md) · [A few predictions each week](challenges.md) · [Every kind of prediction, over and over](replays.md) · [Whether the grading can fail](benchmark.md) · [Decision record](../research/decisions.md) · [Module](../src/statseye/engine/season/yardstick.py) · [Tests](../tests/test_engine_season_yardstick.py)

A league with playoffs, a league with draws and a knockout have little in common. But each has games to come, weeks, and things that a team may do by the end. This puts the same three kinds of question to all of them, at fixed moments of a season gone by, and scores every answer the same way.

```bash
python -m statseye.engine.season yardstick --nba 2026 --soccer .archives/soccer-match-event-dataset --tennis .archives/tennis_pointbypoint --cache .archives/app-cache --into .archives/yardstick
```

The three seasons take about ten minutes together the first time, with four processes at once (`--workers`), and nearly all of that is the NBA. That was with [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). `--cache` keeps the chances of every pairing for another run of the same code, where the forecast [has any to keep](startup.md#what-is-kept). It asks no network for anything. `--sport basketball` and `--sport soccer` are made-up seasons and need no data.

## What is asked

| Kind | Question | Asked of |
|---|---|---|
| `game` | How does it end? Home or away, or a draw where there can be one | every game before the next moment |
| `week` | Does the team win more than half of its games before then? | every team that has several |
| `season` | Does it do each of the things its competition asks about, such as playing in the first round, going down or winning the title? | every team for which that is still open |

The moments are the days a [round](travel.md) can begin on, and on from there as far apart until it is all over: every seventh day of a season, and every day of a tournament. So each game is asked about once. What is asked goes by what was known then, behind the same clock. A copy of the records with everything later taken out is asked the same and gets the same chances, to the ID of the whole.

## The score

How far the chances were from what came: the squared differences, halved. 0 is best and 1 is worst. With two ways to go it is the score a [round](challenges.md) gives somebody, so 50% of everything gets 0.25.

Since some questions are harder than others, two more answer the same ones:

- `even` knows only what is still open. Each way a game can go is as likely as the next, and the places that nobody has yet are shared by all who can still take one.
- `alike` plays the same seasons out with every team as good as every other. It knows the table, the games left and the venue, and nothing of who is good.

Both, the kinds and the score were fixed before any forecast was set beside a result with them. Neither is a model that might replace the forecast. Nothing here is fitted and no two models are compared.

**What counts.** A question counts once everything it is about is over, and whatever is settled early waits for the rest. A team that has won two of three has settled its week, and one that has lost one has not, so taking each as soon as it is settled would take too many of one kind. A season that is not over is not scored by what was settled in it already, which was what was easy to say. What the forecast refused, what was called off and what nobody was asked about is counted and said.

**How sure.** The games of one week share what was known of the teams, so a week is one trial and not each game of it. An error goes by how the weeks differ. Below eight of them none is given, and a difference under three errors is said to be possibly chance. For how a season went no error is given at all: however many teams and weeks are asked about, there was one season.

## The seasons

| | Format | Chances from | Asked about |
|---|---|---|---|
| NBA 2025–26 | a table, a play-in and a bracket | the repository's rating filter, as possessions | 31 moments |
| Premier League 2017–18 | a table with draws, and no playoffs | goals counted so far, drawn toward an average side's by ten games (`places.counted`) | 38 moments |
| Australian Open 2014, women's singles | a knockout of 128 lines | points won on serve and return in the 52 weeks before, drawn toward an average player's by 500 points (`tennis.counted`) | 11 moments |

The last two are formulas with nothing in them that was fitted. Their few numbers are round ones that were written down first, and no others were tried. They are there so that another sport can be lived through and measured. They take no account of whom somebody played, and they are no candidates for a model.

The tennis archive has who met whom on which day. The draw is put together from that: the winner's last match was the final, the one before it a semifinal, and so on down. Who meets whom later is known in the clock once both have got there. Which half was above the other is not on file, so they stand by the names in them, and a line says nothing of who went through. One match of the first round is missing, since the file leaves out what ended early.

## What came of it

On December 19, 2026, 4,000 seasons at each moment, seed 42. Lower is better. The NBA's are of [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team).

| | Scored | Forecast | `alike` | `even` | Nearer than `alike` by |
|---|---|---|---|---|---|
| **NBA** games | 1,060 | 0.2024 | 0.2477 | 0.2500 | 0.0453 (error 0.0064) |
| weeks | 617 | 0.1851 | 0.2288 | 0.2312 | 0.0437 (error 0.0097) |
| season | 4,082 | 0.0947 | 0.0921 | 0.1443 | −0.0026 (one season) |
| **Premier League** games | 354 | 0.2921 | 0.3228 | 0.3333 | 0.0307 (error 0.0068) |
| weeks | 141 | 0.1232 | 0.1323 | 0.1349 | 0.0091 (error 0.0110, which may be chance) |
| season | 1,789 | 0.0646 | 0.0637 | 0.1262 | −0.0009 (one season) |
| **Australian Open** matches | 63 | 0.1884 | 0.2500 | 0.2500 | 0.0616 (error 0.0241, which may be chance) |
| season | 1,088 | 0.1095 | 0.1237 | 0.1256 | 0.0142 (one tournament) |

Two things stand out:

- **Who wins a game is told better by the forecast** than by taking everybody to be alike, in both leagues.
- **How a season ends is not.** In both leagues the forecast did no better than the same table and schedule with every team alike. It was one season of each, so that may be luck. It is also what one would see from chances that are too sure over months. They took each team's strength to be known exactly and to stay as it is, which every forecast counted here said of itself. The ranges for how many games a team will have won [held less than they said](replays.md#what-came-of-it), too. Whether that is the reason is a question for a study with its terms set down first. Nothing was changed for it then.

## Somebody else's answers

```bash
python -m statseye.engine.season yardstick --tennis .archives/tennis_pointbypoint --paper .archives/paper
```

writes the questions alone, with no chance and no outcome in them. An answer is a chance for each way, and they add up to 1. `--answers FILE` scores them beside the others, on the questions that everybody answered.

The moments are to be answered in order. What is asked at one goes by what was known then, so it tells what came of those before.

## What is not claimed

- **That this shows how a forecast will do on games to come.** These seasons are over, and were put together afterwards from files. The numbers of the NBA's rating filter were settled in work that had looked at seasons up to 2025–26, this one with them. It is development evidence, as everything before [the live trial](../research/decisions.md) is.
- **That one sport is forecast better than another.** The questions are alike and the sports are not. Nobody can say how well a match could be told at best.
- **That other people's answers were given without knowing.** Nothing here can tell when they were given.
- **Anything against the market.** No price is in it.
- **That somebody who plays a round is compared with the forecast.** [Their record](record.md) is of their own answers and stays apart from this.
