import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.security import SecretBox  # noqa: E402
from app.services import Services  # noqa: E402


@pytest.fixture()
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", allow_testclient=True)


@pytest.fixture()
def db(settings):
    database = Database(settings)
    database.init_and_migrate()
    yield database
    database.close()


@pytest.fixture()
def svc(db, settings):
    services = Services(db, SecretBox(settings.data_dir))
    services.seed_defaults()
    return services
