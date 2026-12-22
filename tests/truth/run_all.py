"""Every truth test, side by side, and one table: what each research tool was asked and how much of it came out right.
    python tests/truth/run_all.py                          this copy of the server
    SERVER=<folder> python tests/truth/run_all.py          another copy (the one that is live)
    python tests/truth/run_all.py results.json             also writes every count and every miss"""
import concurrent.futures as cf
import glob
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def one(path):
    fd, out = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.unlink(out)                                       # (kit.py makes it)
    r = subprocess.run([sys.executable, path], capture_output=True, text=True, env=dict(os.environ, TRUTH_OUT=out), cwd=HERE)
    try:
        with open(out, encoding="utf-8") as f:
            got = json.load(f)
        os.unlink(out)
    except (ValueError, OSError):
        got = None
    return os.path.basename(path), r.returncode, got, (r.stdout + r.stderr)[-1500:]


def main():
    tests = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    with cf.ThreadPoolExecutor(max_workers=min(6, os.cpu_count() or 2)) as pool:
        res = list(pool.map(one, tests))
    every, bad = {}, 0
    for name, code, got, tail in res:
        if got is None:
            print("%-22s did not finish:\n%s" % (name, tail))
            bad += 1
            continue
        for tool, (right, asked) in got["tools"].items():
            t = every.setdefault(tool, {"right": 0, "asked": 0, "misses": []})
            t["right"] += right
            t["asked"] += asked
        for tool, what, said in got["failed"]:
            every[tool]["misses"].append([what, said])
    for tool, t in every.items():
        print("%-90s %3d of %3d" % (tool[:90], t["right"], t["asked"]))
        bad += t["asked"] - t["right"]
    print("%-90s %3d of %3d" % ("ALL", sum(t["right"] for t in every.values()), sum(t["asked"] for t in every.values())))
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as f:
            json.dump(every, f, ensure_ascii=False, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
