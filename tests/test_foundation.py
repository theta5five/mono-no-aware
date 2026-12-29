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


def test_every_file_is_in_the_guide_to_the_code():
    guide, code = (ROOT / "docs/Working on the code.md").read_text(), ROOT / "src/mono"
    files = {f.name for pattern in ("*.py", "ingest/*.py", "static/*.js") for f in code.glob(pattern)}
    assert len(files) > 90 and not {n for n in files if f"`{n}`" not in guide}
