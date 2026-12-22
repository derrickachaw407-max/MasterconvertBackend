"""How often the app's own choice of test finds a difference that isn't there: made-up studies whose groups come from one average.
Run: python tests/truth/test_alarms11.py"""
import concurrent.futures as cf
import random

from kit import end, ok, tool
import analyze80 as Z


def alarms(job):
    """how often in 100 a difference is found between groups drawn from the same average"""
    sizes, sds, runs, seed = job
    g, hits = random.Random(seed), 0
    names = ["A", "B", "C", "D"][:len(sizes)]
    y, by = {"kind": "number", "label": "Score", "id": "v1"}, {"label": "Group", "id": "v2"}
    for _ in range(runs):
        groups = [[g.gauss(50, sd) for _ in range(n)] for n, sd in zip(sizes, sds)]
        r = (Z._two_groups if len(sizes) == 2 else Z._many_groups)(y, by, names, groups, sum(sizes), None, [])
        hits += r["figures"]["p"] < .05
    return hits


PLANS = [((10, 40), (15, 8), 2400), ((15, 60), (12, 8), 2400), ((20, 20), (10, 10), 2400), ((10, 20, 40), (15, 10, 6), 1000)]
if __name__ == "__main__":
    tool("Statistics: false alarms (made-up studies where the groups are alike)")
    jobs = [(sizes, sds, runs // 4, 100 * k + part) for k, (sizes, sds, runs) in enumerate(PLANS) for part in range(4)]
    with cf.ProcessPoolExecutor(max_workers=4) as pool:
        hits = list(pool.map(alarms, jobs))
    for k, (sizes, sds, runs) in enumerate(PLANS):
        got = 100.0 * sum(hits[4 * k:4 * k + 4]) / runs
        ok(got <= 7.0, "groups of %s, spread %s: about 5 false alarms in 100, never more than 7" % (" and ".join(map(str, sizes)), " and ".join(map(str, sds))), "%.1f in 100" % got)
    end()
