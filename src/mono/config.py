"""Settings, all from environment variables so venv and Docker behave the same."""
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("MNA_DATA_DIR") or "data").expanduser().resolve())
    owner: str = field(default_factory=lambda: os.getenv("MNA_OWNER", "me"))
    password: str = field(default_factory=lambda: os.getenv("MNA_PASSWORD", ""))
    currency: str = field(default_factory=lambda: os.getenv("MNA_CURRENCY", "USD"))
    # Used only when a file's own dates don't settle it: MDY or DMY.
    date_order: str = field(default_factory=lambda: os.getenv("MNA_DATE_ORDER", "MDY").upper())
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MNA_MAX_UPLOAD_MB", "50")))
    # Hostnames the server answers to. Blocks DNS-rebinding attacks on a local app.
    hosts: tuple = field(default_factory=lambda: tuple(
        h.strip() for h in os.getenv("MNA_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mono.db"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"
