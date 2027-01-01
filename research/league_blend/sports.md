# Blend across eight sports

The [paired replay](sports.py) compares the margin and appearance adjustments in v3 with the earlier Blend, which already included the basketball rest adjustment. See the [v4 comparison](schedule.md) and [soccer draw study](draws.md) for later changes. **Probability error fell in all eight sports when starting fresh each season.** With continuous histories the average gain was smaller, and soccer error rose slightly. These are historical comparisons. Some of the same archives informed earlier models, so future performance remains uncertain.

## Results

Half Brier is half the sum of squared errors across the three possible outcomes. Lower is better. Each column pair shows earlier Blend → v3. The two histories overlap and should be read separately.

| Sport | Season restart games | Half Brier | Continuous games | Half Brier |
|---|---:|---:|---:|---:|
| American football | 2,763 | 0.229354 → 0.228489 | 2,895 | 0.224850 → 0.224834 |
| Australian football | 1,345 | 0.217739 → 0.216761 | 1,359 | 0.211554 → 0.211550 |
| Baseball | 7,270 | 0.245280 → 0.245003 | 7,289 | 0.243746 → 0.243729 |
| Basketball | 4,912 | 0.213990 → 0.213745 | 4,920 | 0.211950 → 0.211932 |
| Handball | 904 | 0.221383 → 0.220545 | 920 | 0.210191 → 0.209718 |
| Ice hockey | 6,982 | 0.290542 → 0.290115 | 7,029 | 0.288157 → 0.288147 |
| Soccer | 4,034 | 0.301606 → 0.301053 | 4,116 | 0.293596 → 0.293603 |
| Tennis | 5,510 | 0.225018 → 0.224572 | 5,515 | 0.217897 → 0.217409 |
| **All games** | **33,720** | **0.250477 → 0.250022** | **34,043** | **0.246361 → 0.246260** |

With restarts, mean log loss fell from 0.763399 to 0.762261 and top-pick accuracy rose from 58.10% to 58.25%. American football and baseball had fewer correct picks. With continuous history, log loss fell from 0.753444 to 0.753223 and accuracy rose from 59.26% to 59.32%. Soccer, basketball and ice hockey had fewer correct picks. Tied favourites split credit.

Resampling the eight sports 20,000 times, keeping paired predictions and all games together within each sport, gave 95% intervals for the change in half Brier of −0.000630 to −0.000349 with restarts and −0.000268 to −0.000009 with continuous history. Both intervals for the change in top-pick accuracy included zero. The intervals describe sensitivity to this small set of sports.

### When the sport is unspecified

Running the same games with **Other** and promotion disabled reduced overall half Brier from 0.251046 to 0.250792 with restarts and from 0.246515 to 0.246490 with continuous history. Top picks lost five games of credit with restarts and gained four with continuous history. With restarts, error increased in handball, baseball and tennis. Prefer the named sport when available. This check gives no direct evidence about sports outside the sample.

## What changed

- The additional team rating starts at zero. Each date, compare the margin with the difference in ratings plus a venue allowance. Limit extreme margins to 2.5 times the earlier league scale once available. Add the residuals for each side and divide by its experience plus a sport-specific penalty. The penalty ranges from three games for handball and Australian football to 60 for baseball. Experience is capped at 30 games, with room for every result on the current date. At a season change, carry 65% of strength and half the experience.
- Convert the rating difference to decisive win log odds using the earlier league scale and venue prior. Give this estimate a weight of `240 / (400 + earlier games)`, with the remaining weight on the previous model. Keep the existing debut calculation when a new team plays an opponent with at least five appearances.
- Tennis uses earlier tour appearances. Add `0.08 × log((3 + first appearances) / (3 + second appearances))` to the first player's decisive log odds, limited to ±0.30. Reaching later rounds creates opportunities to play more often. Missing events and partial coverage can distort this signal.
- Draw probabilities are identical in the paired replay. Both models see the same earlier dates. Blank fixtures and results from the current date never enter the ratings for that date.

## Reproduce

Use the locked development environment and the project’s [league archives](../owned/plan.md#licences), [NFL schedule](../trials.sha256), [earlier NBA files](../arena/early.sha256), [recent NBA archive](README.md#reproduce-the-comparison) and [ATP and WTA files](../universal/tour.json). The script reads local files in `.data/own-count`, `.data/nfl.csv`, `.data/arena/earlier`, `.data/nba` and `.data/universal`. It prints aggregate scores only.

```sh
python -m research.league_blend.sports --previous --workers 4
python -m research.league_blend.sports --previous --workers 4 --generic
```

The [season splits](sports.py) separate development and evaluation for this revision. Histories either start fresh each season or carry earlier results forward. Both begin scoring with at least two prior games including a decisive result. Soccer and handball use promotion. Tennis uses neutral matches ordered independently of the winner and grouped by UTC start date. All sports assume results are available by the next date. The samples cover ten competitions and include incomplete seasons. The test covers Blend match forecasts. The Quick, Adaptive, field and season models are unchanged.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
