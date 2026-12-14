# FEAT-058: MovieLens, a second split by person

**Status:** Review · **Sprint:** 5 · **Points:** 2 · **Branch:** `feature/FEAT-058-movielens-by-person`
**Specification section:** "Offline metrics"; needed to compare the algorithms of chapters 4 to 6

## User story

As a developer, I want everyone to be known by the algorithms in one part of the report, so that I can compare those
that follow each person's tastes.

## Acceptance criteria

- [x] The report has a second section: for each person, 70% to learn, 15% for validation, 15% for the test
- [x] Nobody's own later ratings are used to learn about them
- [x] The report warns that other people's later ratings are used, and that the two splits cannot be compared
- [x] The results of the split by date do not change
- [x] The same file and seed give the same report
- [x] All checks pass

## Result

About 580 people are measured, all known, instead of 15 and 9.

**Every content-based algorithm is clearly worse than Popularity** on both parts: NDCG@10 from 0.006 to 0.020, against
0.075 and 0.055. Titles and genres say little about tastes in movies. They remain far better than Random (0.001 and
0.002). The Bayesian average is below Popularity on validation and equal on the test.

This is what the algorithms of sprint 5 have to beat.

## Decisions

Approved with the plan: this split exists for MovieLens only. On the platform, the split by date stays the rule.

Made while building:

- **The columns about known people are left out** when everyone is known: they would repeat the others.
- **Ratings of the same second are cut by movie number.** 23% of them share a second with another one of the same
  person, and the files do not say which came first. The report says so.

## The checks (sprint 4 retrospective)

- **Setup of the screen tests:** one account for all its runs. A failure no longer uses up the registrations.
- **Slowest tests:** no backend test takes more than 5 s. The screen tests were the slowest: 30 to 45 s for each
  width and theme. They now look at four screens at a time, and take 12 to 24 s.
- **The computer ran out of memory during two runs**, with its swap full. Up to 79% of the time was lost waiting, and
  tests that had nothing wrong failed. Nothing in the code was at fault.
- **BUG-006** was found on the way. It has its own file.
