# W622 · Opening lines in the NFL, with nothing tuned

December 22, 2026. Written before any opening line of the NFL was set beside a result, a closing move's direction or the filter. Only counts of clean rows and the spread of the moves were looked at.

## Why

In W621 the opening line of college football moved the filter's way in 59% of the games where the two were three points apart. That was seen and not asked, so it needs a question of its own, elsewhere.

## The test, once

- **Games:** the NFL's regular seasons 2011 to 2021 in the `bookodds-nfl` file, never used before. It is of unclear origin and for research only. A game stays if its two spreads mirror each other, neither is past 25 points, its close is within three points of nflverse's, and the line moved by 10 at most. 2,544 of 2,956 rows do, and most others have the spread and the total swapped. This rule comes before the count, as W621 was misled by slips.
- **The filter:** `statseye.adapt.fit` on the scores of 1999 to 2010 and then on every score as it came. No price.
- **The share** by which the opening is moved is college football's, .1329, as it stands. How a spread is read as a chance comes from nflverse's closing lines of 1999 to 2010.

These NFL results have been seen in earlier rounds, but no opening has.

1. **Does the line move the filter's way?** Where they are three points or more apart and the line moved, in more than half.
2. **Is the moved opening nearer the closing line?** By squared points.
3. **Does it tell who won better than the opening?** By log loss, both read alike.

Each is judged by its 98.3% interval over whole weeks. A yes to the first alone would say that scores know something the opening does not, and no more.

An opening here is not later than the week's first news. The filter is asked on the day, and has seen the few games between the opening and then.
