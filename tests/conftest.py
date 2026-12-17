import pytest
from fastapi.testclient import TestClient

from mono.api import create_app
from mono.config import Settings


class Client(TestClient):
    def send_file(self, name, data, **form):
        data = data.encode() if isinstance(data, str) else data
        r = self.post("/api/sources", files={"files": (name, data)}, data=form)
        assert r.status_code == 200, r.text
        return r.json()[0]

    def ok(self, path, body=None):
        r = self.post(path, json=body or {})
        assert r.status_code == 200, r.text
        return r.json()

    def items(self, **q):
        return self.get("/api/ledger", params={"level": "item", "start": "2000-01-01", **q}).json()["rows"]


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, owner="nathan", password="", currency="USD", date_order="MDY", max_upload_mb=5, hosts=("testserver",))


@pytest.fixture
def app(settings):
    with Client(create_app(settings), headers={"X-Mono": "1"}) as c:
        yield c


@pytest.fixture
def checking(app):
    return app.ok("/api/accounts", {"name": "Checking", "type": "checking"})["id"]
