# Several changes at once

[Scenarios with names](workspace.md) · [Asking in words](ask.md) · [Which questions it answers reliably](trust.md) · [The application](application.md) · [Another history](otherwise.md) · [Module](../src/statseye/engine/season/studio.py) · [Tests](../tests/test_engine_season_studio.py)

A result goes the other way, somebody is hurt, a game is called off, and the final is between two teams nobody expected. The studio takes all of that together, shows what each does by itself, what all do at once, and what they do at once beyond the sum. It is under Simulate in the application, and a command:

```bash
python -m statseye.engine.season studio --as-of 2026-11-03T18:00:00Z --team corran --force game-08-1=corran --cancel game-10-2 --without "Ann Corran=corran" --worth "Ann Corran=5" --games 4 --path "Corran meets Dunmere in the final"
```

With nothing put in, the command says what can be, and lists the next games with the names to give them. `--nba 2026` takes a season of the local archive, `--sport soccer` another invented one.

## What can be different

| | Basketball | Soccer league | Tennis draw | American football |
|---|---|---|---|---|
| **A result** | yes | yes | yes | no |
| **Out or back**, for so many games or all that are left | if you say how many points a game they are worth | if you say how many goals | no, a side is one player | no |
| **Another day** for a game | yes | yes | yes | no |
| **Called off** | a game of the table | yes | no, somebody has to go through | no |
| **Withdrawn** | no | no | yes | no |
| **A way through the knockout rounds** | yes | no, its table decides it | yes | no |

This is asked of the competition at the moment chosen, so a season with no game left says that no game can be moved. Games can be changed where both sides are known. What is further on in the knockout rounds is reached by a way through them. No American football competition is declared here, as its tie-break rules have not been read.

**Out or back.** Nothing here works out what anybody is worth. Whoever asks says it, in points or goals a game, and it is taken from their team in every game they miss, so it also changes the possessions of a game played out. Less than nothing is for somebody who comes back and whom the results so far were made without. The chances rest on those results, so if somebody has missed games already, part of their absence is in them, and taking all of it off again counts that part twice.

**Another day.** The chances know nothing of rest or travel. A game has the same chances on any day. What changes is which games fall into the next days and which ones somebody misses. A game moved to after every other game of the table is still waited for by the knockout rounds, and that is said.

**A way through the rounds** is not put in. It is looked up: of the seasons that were played with the changes, those that went that way. That is learning that it happened, which also says something of everything else, and not making it happen. It can have up to four things in it, such as `meets(corran, dunmere, final)` or "Corran does not reach the final", and it is refused if fewer than 30 seasons go that way. With each thing it says how many are left.

## What each does

Each change is played by itself and all are played together, from the same random numbers, so nothing else differs. For the command above, with 4,000 seasons:

| | Games won | Wins the title |
|---|---|---|
| Alder Bay at Corran goes to Corran | +0.56 | −0.1 pts, unclear |
| Corran at Brinmouth is called off | −0.26 | +0.2 pts, unclear |
| Ann Corran is out for 4 games, worth 5 a game | −0.42 | −0.3 pts, unclear |
| All of them at once | −0.05 | +0.4 pts, unclear |
| What they do beyond the sum | +0.08 | +0.6 pts, unclear |

"Unclear" is a change within three standard errors of nothing. What changes do beyond the sum has an error of its own, from what each simulated season does in all of them. With more than eight changes they are only played together.

Below that is every way the team's season can end: as it is, with what is put in, and with the knockout rounds going that way too, each with [how far it can be relied on](trust.md). Then come the other teams whose chance of the title moves clearly.

Changes that do not go together are refused with the reason, and each says by itself whether it holds. One that was made for an earlier moment may not hold at a later one.

## Everywhere else

What is put in is a [scenario](workspace.md) like any other, so every page shows the season with it, it is in the address, and it can be kept under a name. The way through the rounds is in the address too. It is no part of the scenario, and a kept scenario does not hold it. A scenario without what somebody is worth has the same ID as before.

```bash
python -m statseye.engine.season scenarios save work "Short" --without "Ann Corran=corran" --worth "Ann Corran=5"
```

The application, the command, a workspace and a question in words give the same season for the same changes, with the same ID.

## What is not claimed

- How likely any of it is. The studio says what follows from a change and nothing of whether it comes.
- That a season with something put in would end like this. No season was ever played with these things in it, so its answers are marked as never measured, and nothing of them is graded.
- What anybody is worth. Five points is an assumption, and the answer is as good as that. A team is taken to be worse by the same amount against everybody, and nobody else is taken to play better or worse for it.
- That a change is a cause. What the engine moves is what its chances rest on. It knows nothing of morale, form, rest, travel or what a coach would do.
- That the largest change among many teams and endings means something. The more are looked through, the likelier that one stands out by luck.
