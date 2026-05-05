"""
One-command launcher for Job Agent Multi-Profile.

What this script does:
1) Verifies required environment variable (ANTHROPIC_API_KEY)
2) Verifies required libraries are installed
3) Runs main.py with any arguments you pass through

Usage examples:
  python run_app.py
  python run_app.py --profiles llmops devops
  python run_app.py --skip-scrape
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path


REQUIRED_MODULES = [
    "yaml",   # PyYAML
    "docx",   # python-docx
]

RUNTIME_IMPORTS = [
    "config.loader",
    "store.job_store",
    "output.profile_writer",
    "output.profile_delta_writer",
    "output.writer",
    "agents.scraper_agent",
    "agents.aggregator_agent",
    "agents.skills_extractor",
    "agents.study_guide_agent",
    "agents.interview_prep_agent",
]


def check_api_key() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set.\n"
            "Set it before running, for example in PowerShell:\n"
            '$env:ANTHROPIC_API_KEY="your_api_key_here"'
        )


def check_modules() -> None:
    missing: list[str] = []
    for module in REQUIRED_MODULES:
        try:
            importlib.import_module(module)
        except Exception:
            missing.append(module)

    if missing:
        raise RuntimeError(
            "Missing required libraries: "
            + ", ".join(missing)
            + "\nRun: python scripts/install_dependencies.py"
        )


def check_runtime_imports() -> None:
    missing: list[str] = []
    for module in RUNTIME_IMPORTS:
        try:
            importlib.import_module(module)
        except Exception:
            missing.append(module)

    if missing:
        raise RuntimeError(
            "Project runtime modules are missing or not importable: "
            + ", ".join(missing)
            + "\nEnsure the full project source is present before running."
        )


def run_main(args: list[str]) -> int:
    root = Path(__file__).resolve().parent
    main_path = root / "main.py"
    if not main_path.exists():
        raise FileNotFoundError(f"Could not find {main_path}")

    cmd = [sys.executable, str(main_path), *args]
    return subprocess.call(cmd, cwd=str(root))


def main() -> int:
    try:
        check_api_key()
        check_modules()
        check_runtime_imports()
    except Exception as exc:
        print(f"Preflight check failed: {exc}")
        return 1

    return run_main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
