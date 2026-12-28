#!/usr/bin/env python3
"""TheGradVault content production: every mechanical step, one command.

Run `gv.py -h` for the commands and `gv.py COMMAND -h` for each one.

`doctor` (and `doctor --setup`, which builds the private Python environment)
run on the standard library. Every other command re-runs itself inside that
environment, so the pinned packages are used and the system Python is never
changed. Exit codes: 0 ok, 1 failure or refusal, 2 usage error, 3 the
environment is not set up.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True  # no __pycache__ in the skill folder

from gvlib import env  # noqa: E402

NO_VENV = {"doctor", "-h", "--help", "version"}


def main() -> int:
    argv = sys.argv[1:]
    cmd = argv[0] if argv else "-h"
    if cmd not in NO_VENV and not env.in_venv() and os.environ.get("GV_NO_REEXEC") != "1":
        state = env.venv_state()
        if state != "ready":
            print(f"The Python environment is {state} ({env.venv_dir()}).\n"
                  f"Run: python3 {Path(__file__).name} doctor --setup", file=sys.stderr)
            return 3
        py = str(env.venv_python())
        os.execv(py, [py, str(Path(__file__).resolve()), *argv])
    from gvlib.cli import run

    return run(argv)


if __name__ == "__main__":
    sys.exit(main())
