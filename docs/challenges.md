# A few predictions each week, and what came of them

[A season gone by](travel.md) · [What you believe](beliefs.md) · [How you have done so far](record.md) · [Several people](party.md) · [Choosing the questions](../src/statseye/engine/season/challenge.py) · [Settling them](../src/statseye/engine/season/settle.py) · [Tests](../tests/test_engine_season_challenge.py)

One question about a season takes months to settle. So a round in [a season gone by](travel.md) can also ask about the week ahead. You give a chance for each, say what it rests on, and move the clock. Then you are told what happened, how far off you were, and asked whether it went the way you had reasoned.

```bash
python -m statseye.engine.season travel --nba 2026 --keep .archives/rounds
```

Tick "And a few more each week" when you choose the team.

## What is asked

| | Picked by |
|---|---|
| The question itself | you |
| Their own week | more than half of the team's games in the next seven days |
| An even game | of the week's other games, the one whose sides are nearest in the table |
| A lopsided game | of those left, the one whose sides are furthest apart. It asks about the side with the better record |
| A game you picked | one of the team's on the schedule of that day, however far off. Picked when the round begins, with or without the rest |
| A rival | the same question of the team nearest to yours in the table, of those it is still open for. Asked once, at the start, and left out where nobody is left |

Where two fit a rule alike, it is the one that starts first. The rules look at the table and the schedule of that day and at nothing else (`challenge.asks`). Nobody picked a game for how it went. New ones are asked once the games of the last ones are over. Where there is no game in a week, nothing is asked of it.

Each is kept as the games it was made of. "Two of their next three" stays those three.

## An answer

- **A chance or a range.** A range is kept as one, and no number in it is picked for you.
- **What it rests on.** One of six: how good they are, how they have played lately, who is at home, who is out or back, the games to come, or a feeling. Or say it in words.
- **Or pass.** All that is asked is answered or passed before any forecast is shown. One of the games would otherwise be told by the forecast of another.

What is still open can be answered again after the clock has moved. The first answer is the one that counts. What is settled cannot: a chance of it is refused, and nobody has to answer or pass it for the others to count.

Rounds from before December 20, 2026 can have chances that were given of something settled. They are kept and shown, marked, and no score, mean, comparison or record has them. An answer from before it was settled counts as ever.

## What came of it

Whether something came about is read from the results and the rules, never from a forecast (`settle.came_about`). That no simulated season has something does not show that it cannot be.

| | Settled once |
|---|---|
| Games | enough of them are won, or too few are left |
| A place in the table | every way the games left can go gives it, or rules it out. Where there are too many ways to look at each, once nobody could get enough. Tie-breaks are looked at when all games are played |
| A round, or the title | the ties on the way there are won or lost, game by game |

A game that is called off settles nothing. Where it could have made the difference, the prediction is void and has no score.

What is settled stays behind the clock like everything else. Go back, and it is open again.

## The score

The difference between your chance and what came, 1 or 0, squared. 0 is best, 1 is worst, and somebody who always says 50% gets 0.25. You said 70% and it came about: 0.09. It did not: 0.49. A range is told by what its two ends would score.

The mean is over first answers given before the forecast was shown and before you had been further on in that season. The others are listed and not counted.

Beside it stands how many games it rests on. Two predictions that share a game, or two about one season, are not two separate trials.

The forecast's chance of the day you answered is shown next to yours. It is not scored here.

## As you reasoned?

Once something is settled you can say whether it went the way you had reasoned: yes, partly or no. Somebody can be right for another reason, and wrong with a good one. Only you can tell, and you can change it.

## What is not claimed

- That a score over a few answers says how good you are. Below 30 the page says that it is far too few. Above it, it still depends on which weeks they were. [What many answers show](record.md) is told over all rounds.
- That being nearer than the forecast on something shows that you know more, or the other way round.
- That the games picked are a fair sample of a season. They are an even one, a lopsided one and your own.
- That what an answer is said to rest on is what moved it.
