#!/bin/sh
# Run only after network access and a disposable MariaDB test database are available.
set -eu
: "${TEST_DATABASE_URL:?Set TEST_DATABASE_URL to a dedicated MariaDB database ending in _test}"
python3.15 -c 'import sys; assert sys.version_info[:2] == (3, 15)'
lock_workdir=$(mktemp -d)
trap 'rm -rf "$lock_workdir"' EXIT HUP INT TERM
python3.15 -m venv "$lock_workdir/venv"
lock_python="$lock_workdir/venv/bin/python"
"$lock_python" -m pip install --upgrade pip
"$lock_python" -m pip install --upgrade -r requirements.txt
"$lock_python" -m scripts.check_test_database
"$lock_python" -m pip freeze | LC_ALL=C sort > "$lock_workdir/runtime.txt"
"$lock_python" -m pip install --upgrade -r requirements-dev.txt -c "$lock_workdir/runtime.txt"
"$lock_python" -m pip check
"$lock_python" -m ruff check .
"$lock_python" -m ruff format --check .
"$lock_python" -m mypy app
PYTEST_ADDOPTS= "$lock_python" -m pytest tests --cov=app --cov-report=term-missing
"$lock_python" -m pip freeze | LC_ALL=C sort > "$lock_workdir/all.txt"
cp "$lock_workdir/runtime.txt" requirements.txt
{
    echo '-r requirements.txt'
    LC_ALL=C comm -23 "$lock_workdir/all.txt" "$lock_workdir/runtime.txt"
} > requirements-dev.txt
echo 'Pinned requirements from an installed and tested Python 3.15 environment.'
