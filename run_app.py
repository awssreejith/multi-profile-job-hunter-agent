"""
One-command launcher for Job Agent Multi-Profile.

What this script does:
1) Verifies required environment variable (ANTHROPIC_API_KEY)
2) Verifies required libraries are installed
3) Runs main.py with any arguments you pass through

Usage examples:
  python run_app.py
  python run_app.py --validate-config
  python run_app.py --profiles llmops devops
  python run_app.py --skip-scrape
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import yaml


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


def _resolve_provider_env_var() -> str:
    root = Path(__file__).resolve().parent
    cfg_path = root / "config" / "profiles.yaml"
    if not cfg_path.exists():
        return "ANTHROPIC_API_KEY"
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except Exception:
        return "ANTHROPIC_API_KEY"

    defaults = raw.get("defaults", {})
    provider = raw.get("provider", defaults.get("provider", "anthropic"))
    explicit_env = raw.get("provider_api_key_env", defaults.get("provider_api_key_env"))
    if explicit_env:
        return explicit_env
    return {
        "anthropic": "ANTHROPIC_API_KEY",
        "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }.get(provider, "LLM_API_KEY")


def check_api_key() -> None:
    env_var = _resolve_provider_env_var()
    if not os.environ.get(env_var):
        raise RuntimeError(
            f"{env_var} is not set.\n"
            "Set it before running, for example in PowerShell:\n"
            f'$env:{env_var}=\"your_api_key_here\"'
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
    validate_only = "--validate-config" in sys.argv[1:]
    passthrough_args = [a for a in sys.argv[1:] if a != "--validate-config"]

    try:
        check_api_key()
        check_modules()
        check_runtime_imports()
    except Exception as exc:
        print(f"Preflight check failed: {exc}")
        return 1

    if validate_only:
        print("Configuration validation passed.")
        return 0

    return run_main(passthrough_args)


if __name__ == "__main__":
    raise SystemExit(main())
