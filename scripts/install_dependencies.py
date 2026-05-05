"""
Cross-platform dependency installer for this project.

Works on:
- Windows
- Linux
- macOS
"""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQ_FILE = ROOT / "requirements.txt"


def run(cmd: list[str]) -> None:
    print(f"Running: {' '.join(cmd)}")
    subprocess.check_call(cmd)


def main() -> int:
    print("=== Job Agent Dependency Setup ===")
    print(f"OS: {platform.system()} {platform.release()}")
    print(f"Python: {sys.version.split()[0]}")
    print(f"Python executable: {sys.executable}")

    if not REQ_FILE.exists():
        print(f"Error: requirements file not found at {REQ_FILE}")
        return 1

    # Ensure pip tooling is up to date.
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])

    # Install all project dependencies.
    run([sys.executable, "-m", "pip", "install", "-r", str(REQ_FILE)])

    print("")
    print("Dependency installation completed successfully.")
    print("You can now run: python main.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
