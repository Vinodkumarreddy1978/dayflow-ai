import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import fixtures  # noqa: F401  (puts scripts/ on sys.path)
from dayflow_lib import store
from dayflow_lib.tz import resolve_user_timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "dayflow.py")
IST = resolve_user_timezone("Asia/Kolkata")


def ist(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone(timedelta(hours=5, minutes=30))).astimezone(timezone.utc)


def fresh(now=None):
    return store.new_data("Asia/Kolkata", now or ist(2026, 12, 1, 10), IST)


class TempDir:
    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix="dayflow-test-")
        return self.path

    def __exit__(self, *exc):
        shutil.rmtree(self.path, ignore_errors=True)


def run_cli(*args, env=None):
    full_env = dict(os.environ)
    full_env.update(env or {})
    proc = subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True,
                          encoding="utf-8", env=full_env)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else proc.stdout
    except ValueError:
        payload = proc.stdout
    return proc.returncode, payload, proc.stderr
