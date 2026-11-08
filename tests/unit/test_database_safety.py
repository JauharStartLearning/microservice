import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scripts.check_test_database import validate_test_database_url

ROOT = Path(__file__).resolve().parents[2]
TEST_URL = "mariadb+asyncmy://audit:password@db/audit_test?charset=utf8mb4"
PRIMARY_URL = "mariadb+asyncmy://audit:AUDIT_PASSWORD@db/audit_primary?charset=utf8mb4"


@pytest.mark.parametrize("driver", ["asyncmy", "aiomysql"])
def test_valid_test_database_url_is_preserved(driver):
    value = TEST_URL.replace("asyncmy", driver)
    assert validate_test_database_url(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "not-a-url",
        PRIMARY_URL,
        TEST_URL.replace("audit_test", ""),
        TEST_URL.replace("mariadb+asyncmy", "mysql+asyncmy"),
        TEST_URL.replace("mariadb+asyncmy", "mariadb+pymysql"),
        TEST_URL.replace("?charset=utf8mb4", ""),
        TEST_URL.replace("utf8mb4", "latin1"),
        TEST_URL.replace("@db/", "@db:invalid/"),
        TEST_URL + "&db=audit_primary",
        TEST_URL + "&database=audit_primary",
        TEST_URL + "&init_command=USE%20audit_primary",
        TEST_URL + "&read_default_file=/tmp/mysql.cnf",
        TEST_URL + "&charset=utf8mb4",
    ],
)
def test_unsafe_test_database_url_is_rejected_without_credentials(value):
    with pytest.raises(ValueError) as error:
        validate_test_database_url(value)
    assert "AUDIT_PASSWORD" not in str(error.value)


@pytest.fixture
def fake_tools(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "tools.jsonl"
    # These executables exercise orchestration without Docker, pip installs, or database access.
    source = f"#!{sys.executable}\n" + textwrap.dedent("""\
        import json
        import os
        from pathlib import Path
        import sys

        tool = Path(sys.argv[0]).name
        args = sys.argv[1:]
        if tool in ("python", "python3.15"):
            if args[:2] == ["-m", "venv"]:
                target = Path(args[2]) / "bin" / "python"
                target.parent.mkdir(parents=True)
                target.write_text(Path(sys.argv[0]).read_text())
                target.chmod(0o755)
                sys.exit(0)
            if args[:2] == ["-m", "scripts.check_test_database"] or args[:1] == ["-c"]:
                os.execv(sys.executable, [sys.executable, *args])
        with Path(os.environ["TEST_TOOL_LOG"]).open("a") as output:
            output.write(json.dumps({"tool": tool, "args": args,
                "pytest_addopts": os.environ.get("PYTEST_ADDOPTS"),
                "database_url": os.environ.get("DATABASE_URL")}) + "\\n")
        if args[:3] == ["-m", "pip", "freeze"]:
            print("SQLAlchemy==2.0.44")
        if tool == "pytest" or args[:2] == ["-m", "pytest"]:
            sys.exit(int(os.environ.get("TEST_PYTEST_EXIT", "0")))
        """)
    for name in ("python", "python3.15", "docker", "alembic", "pytest"):
        path = bin_dir / name
        path.write_text(source)
        path.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("TEST_TOOL_LOG", str(log))
    monkeypatch.setenv("PYTEST_ADDOPTS", '-m "not integration"')
    return bin_dir, log


@pytest.mark.parametrize(
    "url",
    [PRIMARY_URL, TEST_URL + "&db=audit_primary", TEST_URL + "&init_command=USE%20audit_primary"],
)
def test_make_rejects_primary_database_before_any_external_command(fake_tools, url):
    bin_dir, log = fake_tools
    result = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "test-integration",
            f"VENV={bin_dir}",
            f"TEST_DATABASE_URL={url}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "ending in _test" in result.stderr
    assert "AUDIT_PASSWORD" not in result.stdout + result.stderr
    assert not log.exists()


@pytest.mark.parametrize("test_exit", [0, 1])
def test_make_clears_pytest_filters_and_downgrades_only_after_success(
    fake_tools, monkeypatch, test_exit
):
    bin_dir, log = fake_tools
    monkeypatch.setenv("TEST_PYTEST_EXIT", str(test_exit))
    result = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "test-integration",
            f"VENV={bin_dir}",
            f"TEST_DATABASE_URL={TEST_URL}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert (result.returncode == 0) == (test_exit == 0), result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [call["tool"] for call in calls] == (
        ["docker", "alembic", "pytest", "alembic"]
        if test_exit == 0
        else ["docker", "alembic", "pytest"]
    )
    assert next(call for call in calls if call["tool"] == "pytest")["pytest_addopts"] == ""
    migrations = [call for call in calls if call["tool"] == "alembic"]
    assert all(call["database_url"] == TEST_URL for call in migrations)
    assert migrations[0]["args"] == ["upgrade", "head"]
    if test_exit == 0:
        assert migrations[-1]["args"] == ["downgrade", "base"]


@pytest.mark.parametrize("url", [PRIMARY_URL, TEST_URL])
def test_lock_script_validates_database_and_clears_pytest_filters(
    fake_tools, tmp_path, monkeypatch, url
):
    _, log = fake_tools
    project = tmp_path / "project"
    (project / "scripts").mkdir(parents=True)
    names = (
        "requirements.txt",
        "requirements-dev.txt",
        "scripts/lock-dependencies.sh",
        "scripts/check_test_database.py",
    )
    for name in names:
        shutil.copy2(ROOT / name, project / name)
    monkeypatch.setenv("TEST_DATABASE_URL", url)
    result = subprocess.run(
        ["sh", "scripts/lock-dependencies.sh"],
        cwd=project,
        capture_output=True,
        text=True,
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    test_calls = [call for call in calls if call["args"][:2] == ["-m", "pytest"]]
    if url == PRIMARY_URL:
        assert result.returncode != 0
        assert "ending in _test" in result.stderr
        assert "AUDIT_PASSWORD" not in result.stdout + result.stderr
        assert not test_calls
        for name in ("requirements.txt", "requirements-dev.txt"):
            assert (project / name).read_bytes() == (ROOT / name).read_bytes()
    else:
        assert result.returncode == 0, result.stderr
        assert len(test_calls) == 1 and test_calls[0]["pytest_addopts"] == ""
        assert "Pinned requirements" in result.stdout
