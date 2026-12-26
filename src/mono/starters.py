"""Turns the starting patterns in categories.py into ordinary rules the user can read and change."""
import json
import re

from .categories import MORE_RULES, RULES
from .db import insert, now, one, rows


def _split(pattern):
    """Parts between top-level | signs."""
    out, depth, part, k = [], 0, "", 0
    while k < len(pattern):
        c = pattern[k]
        if c == "\\":
            part += pattern[k:k + 2]
            k += 2
            continue
        depth += (c == "(") - (c == ")")
        if c == "|" and not depth:
            out.append(part)
            part = ""
        else:
            part += c
        k += 1
    return [*out, part]


def _spell(part):
    """Every plain text a simple pattern stands for, or None when it isn't that simple."""
    texts, k = [""], 0
    while k < len(part):
        c = part[k]
        if c == "(":
            depth, end = 1, k + 1
            while depth:
                depth += {"(": 1, ")": -1}.get(part[end], 0)
                end += 1
            inner = part[k + 1:end - 1]
            if inner.startswith("?"):
                return None
            options = []
            for o in _split(inner):
                spelled = _spell(o)
                if spelled is None:
                    return None
                options += spelled
            k = end
        elif c == "\\":
            if part[k + 1].isalnum():
                return None
            options, k = [part[k + 1]], k + 2
        elif c in ".*+^$[]{}":
            return None
        else:
            options, k = [c], k + 1
        if k < len(part) and part[k] == "?":
            options, k = [*options, ""], k + 1
        texts = [t + o for t in texts for o in options]
        if len(texts) > 12:
            return None
    return texts


def conditions(pattern, way=None):
    """The readable form of a pattern: contains, has the word, and a pattern only where nothing simpler will do."""
    found = {"contains": [], "word": [], "pattern": []}
    for part in _split(pattern):
        whole = part.startswith(r"\b") and part.endswith(r"\b")
        texts = _spell(part[2:-2] if whole else part)
        if texts and all(t.strip() == t and t for t in texts) and not (whole and any(not (t[0].isalnum() and t[-1].isalnum()) for t in texts)):
            found["word" if whole else "contains"] += texts
        else:
            found["pattern"].append(part)
    leaf = lambda field, test, values: {"field": field, "test": test, "values": values, "not": False}
    who = [leaf("who", t, list(dict.fromkeys(v))) for t, v in found.items() if v]
    who = who[0] if len(who) == 1 else {"op": "any", "of": who}
    return {"op": "all", "of": [who, *([leaf("way", "is", ["in" if way > 0 else "out"])] if way else [])]}


def seed(conn, later=False):
    """Runs once, and once more for the ones added later. Categories the user renamed since are followed."""
    renamed = {}
    for d in rows(conn, "SELECT changes FROM decision WHERE action='edit' AND undone_at IS NULL AND summary LIKE 'Changed category %' ORDER BY id"):
        for c in json.loads(d["changes"]):
            if c["table"] == "category" and c["before"] and c["after"] and c["before"]["name"] != c["after"]["name"]:
                renamed[c["before"]["name"]] = c["after"]["name"]
    more = len(RULES)
    for n, (name, pattern, *way) in enumerate(MORE_RULES if later else RULES + MORE_RULES, start=1 + (one(conn, "SELECT COALESCE(MAX(position),0) n FROM rule WHERE starter=1")["n"] if later else 0)):
        for _ in range(10):
            name = renamed.get(name, name)
        if one(conn, "SELECT id FROM category WHERE name=?", name):
            insert(conn, "rule", name=f"{name}, more names" if later or n > more else name, position=n, conditions=json.dumps(conditions(pattern, *way)), category=name, starter=1, created_at=now())
