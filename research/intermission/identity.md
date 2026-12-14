# W339 · Names, participation and opportunity

Identify the ESPN numeric athlete by the supplied display-name directory
and resolve it to a unique season NBA ID using the existing catalogs.
Use only the athlete ID and name from the box, never the starter,
minutes, stat, active, injury or DNP fields. The retrospective directory
may include corrected spellings. No fuzzy matching. Align with the
pregame candidate ID and side. No postgame appearance filter. Include
every candidate with an individually credited first-half play or an
entry or exit. Exclude team-only events. Keep minutes reconstruction
flags and games with incomplete coverage, report disagreements.

Credit made shots and rebounds to the first listed athlete. Require a
made field goal and an explicitly described assist to credit its second
athlete. Count threes by score value. Count personal, shooting, loose
ball, offensive, take and flagrant fouls. Exclude duplicate turnover
descriptions and technicals. Count free throws separately from field
attempts. For each quarter, an exit first implies an opener. An entry
first implies a reserve. With activity and no substitution assume the
entire quarter. Carry the last position only within a quarter, never
across a break. Missing substitutions, clock conflicts and foul
classifications make these approximate. Use only cumulative information
through the second-quarter end event. Outcome checks do not repair rows.
