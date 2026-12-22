"""The parts of app.py a test needs, without starting the server: the functions asked for and everything they use, taken from
the file as it is (no Flask, no database, no network). part("search_papers", "_rs_pick") -> a namespace holding them."""
import ast
import importlib
import logging
import os
import sys

from kit import HERE  # noqa: F401  (kit puts the server's folder on the path)

SERVER = os.environ.get("SERVER") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BUILT = dir(__builtins__) if not isinstance(__builtins__, dict) else list(__builtins__)


def _names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _defs():
    src = open(os.path.join(SERVER, "app.py"), encoding="utf-8").read()
    by, order = {}, {}
    for i, node in enumerate(ast.parse(src).body):
        got = []
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            got = [node.name]
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                got += [n.id for n in ast.walk(t) if isinstance(n, ast.Name)]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            got = [(a.asname or a.name.split(".")[0]) for a in node.names]
        elif isinstance(node, (ast.For, ast.If, ast.Try, ast.With)):
            got = [n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
            got += [a.asname or a.name.split(".")[0] for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names]
        for g in got:
            by.setdefault(g, []).append(node)
        order[id(node)] = i
    return by, order


def part(*wanted, **given):
    """the named functions of app.py in a namespace of their own; given: names to use in place of the file's (a fake index)"""
    by, order = _defs()
    need, seen, todo = {}, set(), list(wanted)
    while todo:
        name = todo.pop()
        if name in seen or name in given or name not in by:
            continue
        seen.add(name)
        for node in by[name]:
            if id(node) in need:
                continue
            need[id(node)] = node
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                node.decorator_list = []                  # (a route's decorators belong to the server)
            todo += list(_names(node))
    ns = {"__name__": "app_part", "__file__": os.path.join(SERVER, "app.py"), "logger": logging.getLogger("test"), "os": os, "sys": sys}
    ns.update(given)
    for _k, node in sorted(need.items(), key=lambda kv: order[kv[0]]):
        try:
            exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
        except ImportError as e:
            for a in getattr(node, "names", []):          # (a library that isn't here: the test must not need it)
                ns.setdefault(a.asname or a.name.split(".")[0], None)
            ns.setdefault("_missing", []).append(str(e))
        except Exception as e:                            # (a line that needs the running server: what needs it fails in its test)
            ns.setdefault("_broken", []).append("line %s: %s: %s" % (getattr(node, "lineno", "?"), e.__class__.__name__, e))
    ns.update(given)
    return type("Part", (), {"__getattr__": lambda self, k: ns[k], "ns": ns})()
