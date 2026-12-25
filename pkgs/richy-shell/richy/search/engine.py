"""Spotlight-style search over everything launchable on RichyOS (pure logic, no Qt).

Sources: games (Steam, ROMs, Vita3K, Windows programs), desktop apps (incl. Flatpak), settings and power
actions from the XMB library, plus files in the user's folders. Extras: an arithmetic calculator, recents,
and a web-search row. Every result is a dict with an ``argv`` list; nothing here builds shell strings.
"""
from __future__ import annotations

import ast
import json
import math
import operator
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

from ..files.model import kind_of as file_kind

KIND_BY_PREFIX = {"steam": "game", "rom": "game", "vita": "game", "heroic": "game", "win": "windows",
                  "app": "app", "set": "setting", "pwr": "power", "file": "file"}
KIND_BIAS = {"game": 30, "windows": 25, "app": 20, "setting": 5, "power": 0, "file": -10, "item": 0}
# What an item without a picture of its own shows (files: by what kind of file they are).
ICON_BY_PREFIX = {"steam": "richy-games", "heroic": "richy-games", "rom": "richy-retro", "vita": "richy-retro", "win": "richy-windows",
                  "app": "richy-apps", "set": "richy-settings", "pwr": "richy-power"}
EMPTY_QUERY_ORDER = ("game", "windows", "app", "setting", "power")
_PLAIN_NUMBER = re.compile(r"^\s*[+-]?\d+(\.\d+)?\s*$")


# ---- fuzzy matching -----------------------------------------------------------------------------
def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def _score_one(q: str, t: str) -> float:
    if not q or not t:
        return 0.0
    if q == t:
        return 1000.0
    if t.startswith(q):
        return 800.0 - min(len(t) - len(q), 100) * 0.5
    if any(w.startswith(q) for w in re.split(r"[\s._\-/]+", t) if w):
        return 600.0 - min(len(t), 100) * 0.2
    if q in t:
        return 400.0 - min(len(t), 100) * 0.2
    pos, first = -1, -1
    for ch in q:
        pos = t.find(ch, pos + 1)
        if pos < 0:
            return 0.0
        first = pos if first < 0 else first
    span = pos - first + 1
    return 100.0 + 100.0 * len(q) / max(span, len(q))


def fuzzy_score(query: str, text: str) -> float:
    """0 = no match; larger is better. exact > prefix > word start > substring > in-order letters."""
    q, t = _norm(query.strip()), _norm(text)
    whole = _score_one(q, t)
    if whole or " " not in q:
        return whole
    parts = [_score_one(tok, t) for tok in q.split()]
    return 0.0 if not all(parts) else min(parts) * 0.8


# ---- calculator ---------------------------------------------------------------------------------
_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10,
          "ln": math.log, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil}
_CONSTS = {"pi": math.pi, "e": math.e}
_BIG = 1e300


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 1000:
            raise ValueError("exponent too large")
        return _BINOPS[type(node.op)](a, b)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS
            and len(node.args) == 1 and not node.keywords):
        return _FUNCS[node.func.id](_eval(node.args[0]))
    raise ValueError("not plain arithmetic")


def calc(query: str):
    """Value of a plain arithmetic expression as a string, or None. Never executes arbitrary code."""
    q = query.strip()
    if not q or len(q) > 100:
        return None
    try:
        v = _eval(ast.parse(q, mode="eval"))
    except (SyntaxError, ValueError, ArithmeticError, TypeError, RecursionError, MemoryError):
        return None
    if isinstance(v, complex) or (isinstance(v, float) and not math.isfinite(v)) or abs(v) > _BIG:
        return None
    if isinstance(v, int) and abs(v) < 10 ** 15:
        return str(v)
    return f"{v:.12g}"


# ---- files --------------------------------------------------------------------------------------
def scan_files(roots, max_depth: int = 3, limit: int = 4000) -> list:
    items = []
    for root in map(Path, roots):
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for cur, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            if len(Path(cur).parts) - base_depth >= max_depth:
                dirs[:] = []
            for name in sorted(files):
                if name.startswith("."):
                    continue
                if len(items) >= limit:
                    return items
                path = Path(cur) / name
                items.append({"id": f"file:{path}", "title": name, "subtitle": str(cur), "icon": "",
                              "argv": ["xdg-open", str(path)]})
    return items


# ---- recents ------------------------------------------------------------------------------------
class Recents:
    def __init__(self, path, keep: int = 8):
        self.path, self.keep, self.items = (Path(path) if path else None), keep, []
        if self.path:
            try:
                data = json.loads(self.path.read_text())
                if isinstance(data, list):
                    self.items = [d for d in data if isinstance(d, dict) and d.get("id") and d.get("argv")][:keep]
            except (OSError, ValueError):
                pass

    def add(self, item: dict) -> None:
        if item.get("kind") in ("calc", "web") or not item.get("argv"):
            return
        keep = {k: item.get(k, "") for k in ("id", "title", "subtitle", "icon")}
        keep["argv"] = list(item["argv"])
        self.items = [keep] + [i for i in self.items if i["id"] != keep["id"]]
        self.items = self.items[:self.keep]
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.items))
            except OSError:
                pass


# ---- the index ----------------------------------------------------------------------------------
def kind_of(item_id: str) -> str:
    return KIND_BY_PREFIX.get(item_id.split(":", 1)[0], "item")


def icon_of(it: dict) -> str:
    prefix = it["id"].split(":", 1)[0]
    if it.get("icon"):
        return it["icon"]
    return f"richy-kind-{file_kind(it['title'])}" if prefix == "file" else ICON_BY_PREFIX.get(prefix, "")


def _result(it: dict, kind: str, score: float) -> dict:
    return {"id": it["id"], "title": it["title"], "subtitle": it.get("subtitle", ""), "icon": icon_of(it),
            "argv": list(it["argv"]), "kind": kind, "score": round(score, 2)}


class Index:
    def __init__(self, items, recents: Recents | None = None):
        self.items = list(items)
        self.recents = recents or Recents(None)

    def search(self, query: str, limit: int = 12) -> list:
        """Best matches first. The web-search row is appended after the ``limit`` real results."""
        q = query.strip()
        if not q:
            return self._suggestions(limit)
        recent_pos = {i["id"]: n for n, i in enumerate(self.recents.items)}
        scored = []
        for it in self.items:
            kind = kind_of(it["id"])
            s = max(fuzzy_score(q, it["title"]), fuzzy_score(q, it.get("subtitle", "")) * 0.3)
            if s <= 0:
                continue
            s += KIND_BIAS.get(kind, 0)
            if it["id"] in recent_pos:
                s += 80 - 8 * recent_pos[it["id"]]
            scored.append((s, it, kind))
        scored.sort(key=lambda t: (-t[0], t[1]["title"].casefold()))
        out = [_result(it, kind, s) for s, it, kind in scored[:limit]]
        value = None if _PLAIN_NUMBER.match(q) else calc(q)
        if value is not None:
            out.insert(0, {"id": "calc", "title": value, "subtitle": f"{q} =  (Enter copies)", "icon": "richy-calculator",
                           "argv": ["wl-copy", value], "kind": "calc", "score": 9999})
        out.append({"id": "web", "title": f"Search the web for “{q}”", "subtitle": "DuckDuckGo", "icon": "richy-web",
                    "argv": ["xdg-open", "https://duckduckgo.com/?q=" + quote(q, safe="")], "kind": "web", "score": 0})
        return out

    def _suggestions(self, limit: int) -> list:
        out, seen = [], set()
        by_id = {it["id"]: it for it in self.items}
        for r in self.recents.items:
            it = by_id.get(r["id"], r)
            out.append(_result(it, kind_of(it["id"]), 500))
            seen.add(it["id"])
        rest = [it for it in self.items if it["id"] not in seen and kind_of(it["id"]) in EMPTY_QUERY_ORDER]
        rest.sort(key=lambda it: (EMPTY_QUERY_ORDER.index(kind_of(it["id"])), it["title"].casefold()))
        out += [_result(it, kind_of(it["id"]), 100) for it in rest]
        return out[:limit]


def default_file_roots() -> list:
    home = Path.home()
    return [home / d for d in ("Documents", "Downloads", "Desktop", "Pictures", "Music", "Videos")]


def build_index(env, file_roots=None, recents_path=None) -> Index:
    from .. import library
    # The Recent row only repeats games that already sit in their own category, so it is not indexed a second time.
    items = [it for cat in library.build_categories(env) if cat["id"] != "recent" for it in cat["items"]]
    items += scan_files(default_file_roots() if file_roots is None else file_roots)
    path = recents_path if recents_path is not None else Path.home() / ".local/state/richy/search-recent.json"
    return Index(items, Recents(path))
