# Truth tests

Each file asks a research tool something whose right answer is known before the tool is asked, and says PASS or FAIL.
Right answers come from outside the tool: a published or certified figure, a worked example from the method's own paper,
every arrangement counted one by one, numpy's linear algebra, or made-up studies whose truth was set when they were made.

    python tests/truth/run_all.py                    # everything, side by side (about half a minute; numpy, python-docx, openpyxl)
    SERVER=<folder> python tests/truth/run_all.py    # another copy of the server, with the same questions

No network, no database, no AI, no cost. `slice_app.py` takes the functions a test needs out of `app.py` as they are, so a
research question can be run end to end without starting the server.

Three more checks sit beside these:

    python tests/truth/cross_scipy.py 200            # the app's sums beside SciPy's and statsmodels' (pip install scipy statsmodels)
    python tests/test_research11_routes.py           # files as people save them, through a running test copy (tests/local_server.py)
    python tests/truth/speed11.py                    # four times the rows never take eight times as long, in any analysis (a minute or two)

On 22 December 2026 the first compared 16,949 figures of 52 kinds on 200 made-up data sets; the largest gap was 0.0000005.
The second passed 61 of 61: commas, semicolons with decimal commas, tabs, older Western letters, Excel and Arabic numbers all
give the same answer, and the same file asked twice does too.
The third was written when 20,000 rows, the most a file may hold, took over two and a half minutes: the look over each file
worked the middle out again for every answer. It now takes about five seconds.

## First scores (22 December 2026)

| | right | asked |
|---|---|---|
| Version 10.0 (commit ad7fc67) | 196 | 429 |
| Version 11, first sight of the held-out claim sentences | 16 of 24 overclaims caught, 16 of 16 fair sentences kept | |
| Version 11 | 429 | 429 |

About half of 10.0's misses were wrong results, and the rest were checks or methods it did not have. The tests were
written before each fix (AGENTS.md, rule 3), so 429 of 429 says that what was found is fixed. It does not say that nothing
else is wrong: `test_claims11b.py` shows how new sentences fare at first sight (two in three), and that is the fairer
picture of the claim checks. When you change a rule, write new sentences first and keep their first score here.

## What the tests can't see

- The live paper indexes (OpenAlex, Semantic Scholar, Europe PMC, Crossref): the search is tested with made-up indexes.
- Ramz's own writing: whether a sentence is backed by its paper is first judged by the model, and that costs money to test.
- Claims in languages other than English: the rules that catch overclaims read English. Figures, citations, lists and files
  are read in every language of the app.
- Whether a study was done well. The app says so each time.

## Standards, and where they were read

| What | Standard | Read at |
|---|---|---|
| How sure an answer from papers is | GRADE: where studies start, five reasons to go down | BMJ Best Practice, What is GRADE? |
| p-values | American Statistical Association, six principles (Wasserstein & Lazar 2016) | PMC5088632 |
| Agreement of raters | ICC .50, .75, .90, judged by its interval (Koo & Li 2016) | PMC4913118 |
| Studies put together | Hartung-Knapp-Sidik-Jonkman, never narrower than the plain interval; prediction interval from five studies; asymmetry from ten | Cochrane Handbook, chapters 10 and 13 |
| Interviews | 9 to 17, for people much alike and a narrow question (Hennink & Kaiser 2022) | PubMed 34785096 |
| People drawn in groups | design effect 1.5 | WHO STEPS manual, part 2, section 2 |
| Two groups | Welch's t-test as the usual one (Delacre, Lakens & Leys 2017) | DOAJ, the abstract |
| Survey length | 10 to 15 minutes best, 20 to 25 the most (Revilla & Höhne 2020) | the paper |
| Means of whole numbers | GRIM (Brown & Heathers 2017) | the R package scrutiny's guide |
| Sample sizes | Cohen 1992, table 2 | the table's own figures in `test_size11.py` |
