import atexit
import sys
from pathlib import Path

# CI 诊断（Windows 构建曾出现全部测试通过后进程 exit code 1，构建转绿后移除）：
# sessionfinish 打印 pytest 自己的 exitstatus，atexit 打印进程正常退出标记，
# 两者与最终 exit code 对照可区分是 pytest 返回 1 还是进程被外部终止。
atexit.register(lambda: sys.stderr.write("CI-DIAG atexit reached\n"))


def pytest_sessionfinish(session, exitstatus):
    sys.stderr.write(f"CI-DIAG sessionfinish exitstatus={exitstatus}\n")
    sys.stderr.flush()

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
