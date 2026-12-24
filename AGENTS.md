# Working on Academic-Home (server)

These rules apply to anyone changing this repository, people and coding agents alike.

## The three rules

1. **Verify. Never declare done from memory.**
   Say a change works only after you have just run the tests (or called the route) and seen it work.
   "It worked last time" or "it should work" is not done. If something could not be checked, say so plainly.

2. **No cheats. Never weaken a check to make it pass.**
   Do not delete, skip, loosen or comment out a test or an `ok(...)` line, and do not change what a test
   expects so broken code passes. Fix the code instead. A test may change only when it was itself wrong,
   and the commit must say why.

3. **Repro first. For a bug, write the smallest test that fails, then fix it.**
   Before fixing a bug, add a test in `tests/` that shows it failing. Fix the bug, run the test again and
   see it pass, and keep the test.

## Tests

Each file prints PASS/FAIL lines and ends with ALL PASS (exit code 0) or a count of failures.

- `python tests/truth/run_all.py` — every research tool held to answers known to be right (no database, no network;
  half a minute; see `tests/truth/README.md`). A change to a research tool needs a new question there first.
- `python tests/test_voices91.py` — slide designs' type and Morph motions (no database).
- `python tests/test_analyze90.py` — the analyses (numpy, scipy, statsmodels).
- `python tests/test_server90.py` — handout sale, sign-in with an emailed code, research plans.
- `python tests/test_accounts116.py` — accounts from sign-up to logging out, one check for each thing an account's owner can count on.
- `python tests/test_feedback92.py` — rating Ramz's answers, and the owner's summary.

The server tests need a throwaway Postgres in `TEST_DATABASE_URL` (never the real database) and, for the
handout, `HANDOUT_KEY`. `tests/local_server.py` runs a test copy of the server with made-up accounts and a
fixed Ramz answer, which the web repository's screen checks use.

Run all of them before every merge, and say in the pull request what you ran.

## Notes

- The app's helper is called Ramz. The word "AI" never appears in text a person sees.
- This repository is public. Never commit the plain handout, keys, or real people's details.
