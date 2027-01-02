# Plan: how many seasons the NFL is learned from

Written on 2 January 2027, after the develop half was scored ([output](nfl-develop.txt)) and before the test half was.

On 2,173 games of the eight seasons that began in the even years from 2010 to 2024, seven seasons lowered the half Brier score by 0.00116
against the three that the site uses. Five gave 0.00078 and ten 0.00115.

**What is scored, once:** the nine seasons that began in the odd years from 2009 to 2025, with the same code.

**The rule.** The site learns the NFL from seven seasons if for seven less three the 95% interval of the half Brier score over all
games is below 0 and the log loss is lower. Else three stay. Five and ten are told, but cannot be chosen any more.
