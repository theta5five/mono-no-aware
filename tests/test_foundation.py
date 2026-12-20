"""The foundation names the tests that keep it. This makes sure those names stay real."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_every_check_the_foundation_names_exists():
    named = set(re.findall(r"`(test_\w+)`", (ROOT / "docs/Foundation.md").read_text()))
    there = {n for f in (ROOT / "tests").glob("test_*.py") for n in re.findall(r"^def (test_\w+)", f.read_text(), re.M)}
    assert len(named) > 20 and named <= there, named - there


def test_links_between_the_documents_lead_somewhere():
    docs = {p.stem: p.read_text() for p in (ROOT / "docs").glob("*.md")}
    links = {(name, target) for name, text in docs.items() for target in re.findall(r"\[\[([^\]|#]+)", text)}
    assert not {(a, b) for a, b in links if b not in docs}
