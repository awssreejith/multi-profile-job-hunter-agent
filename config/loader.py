"""
config/loader.py
=================
Loads and validates both the legacy single-role companies.yaml
AND the new multi-profile profiles.yaml.

Public API
----------
load_config(path)         → single flat cfg dict (legacy, used internally)
load_profiles(path)       → list of full per-profile cfg dicts
profile_store_path(id)    → Path("store/<profile_id>/db.json")
"""

import os
from pathlib import Path

import yaml


DEFAULT_PROVIDER = "anthropic"
DEFAULT_MODEL = "claude-sonnet-4-20250514"
DEFAULT_PROVIDER_KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
}


# ── Single-profile loader (legacy / internal use) ─────────────────────────────

def load_config(path: str = "config/companies.yaml") -> dict:
    """Load a single-profile YAML config (original format)."""
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"Config not found: {cfg_path.resolve()}\n"
            "Copy config/companies.yaml.example → config/companies.yaml"
        )
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)

    provider = cfg.get("provider", DEFAULT_PROVIDER)
    provider_api_key_env = cfg.get("provider_api_key_env")
    api_key = _get_api_key(provider=provider, provider_api_key_env=provider_api_key_env)

    cfg["provider"] = provider
    cfg["provider_api_key_env"] = provider_api_key_env or DEFAULT_PROVIDER_KEY_ENV.get(provider, "LLM_API_KEY")
    cfg["api_key"] = api_key
    # Backward compatibility with existing agent code that may expect this field.
    if provider == "anthropic":
        cfg["anthropic_api_key"] = api_key
    cfg.setdefault("role_title", "LLMOps")
    cfg.setdefault("experience_levels", ["mid", "senior"])
    cfg.setdefault("max_jobs_per_source", 15)
    cfg.setdefault("output_dir", "output")
    cfg.setdefault("model", DEFAULT_MODEL)
    cfg.setdefault("job_boards", [])
    return cfg


# ── Multi-profile loader ───────────────────────────────────────────────────────

def load_profiles(path: str = "config/profiles.yaml") -> list[dict]:
    """
    Load profiles.yaml and return a list of fully-resolved per-profile
    config dicts. Each dict is ready to pass into any agent.
    Only enabled profiles are returned.
    """
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"Profiles config not found: {cfg_path.resolve()}\n"
            "Copy config/profiles.yaml.example → config/profiles.yaml"
        )
    with open(cfg_path) as f:
        raw = yaml.safe_load(f)

    provider = raw.get("provider", defaults.get("provider", DEFAULT_PROVIDER))
    provider_api_key_env = raw.get("provider_api_key_env", defaults.get("provider_api_key_env"))
    api_key = _get_api_key(provider=provider, provider_api_key_env=provider_api_key_env)
    defaults = raw.get("defaults", {})
    shared_boards = raw.get("job_boards", [])
    shared_companies = raw.get("companies", [])
    output_dir = raw.get("output_dir", "output")
    output_filename = raw.get("output_filename", "Career_Intelligence_Report.docx")

    resolved = []
    for profile in raw.get("profiles", []):
        if not profile.get("enabled", True):
            continue

        pid = profile["id"]
        label = profile.get("label", pid)

        cfg = {
            # identity
            "profile_id":    pid,
            "profile_label": label,

            # search
            "role_title":        profile["role_title"],
            "role_aliases":      profile.get("role_aliases", []),
            "experience_levels": profile.get("experience_levels",
                                             defaults.get("experience_levels", ["mid", "senior"])),

            # sources — profile can override the shared lists
            "job_boards": profile.get("job_boards", shared_boards),
            "companies":  profile.get("companies", shared_companies),

            # scraper
            "max_jobs_per_source":     profile.get("max_jobs_per_source",
                                                    defaults.get("max_jobs_per_source", 15)),
            "scraper_delay_seconds":   defaults.get("scraper_delay_seconds", 2),
            "scraper_timeout_seconds": defaults.get("scraper_timeout_seconds", 30),
            "headless_browser":        defaults.get("headless_browser", True),

            # LLM
            "provider":          provider,
            "provider_api_key_env": provider_api_key_env or DEFAULT_PROVIDER_KEY_ENV.get(provider, "LLM_API_KEY"),
            "model":             defaults.get("model", DEFAULT_MODEL),
            "max_tokens":        defaults.get("max_tokens", 4096),
            "api_key":           api_key,

            # output — all profiles share one document
            "output_dir":      output_dir,
            "output_filename": output_filename,

            # store — each profile gets its own isolated store directory
            "store_dir": f"store/{pid}",
        }
        # Backward compatibility with existing agent code that may expect this field.
        if provider == "anthropic":
            cfg["anthropic_api_key"] = api_key
        resolved.append(cfg)

    if not resolved:
        raise ValueError(
            "No enabled profiles found in profiles.yaml. "
            "Set enabled: true on at least one profile."
        )
    return resolved


# ── Store path helpers ─────────────────────────────────────────────────────────

def profile_store_path(profile_id: str) -> Path:
    return Path(f"store/{profile_id}/db.json")


def profile_store_dir(profile_id: str) -> Path:
    return Path(f"store/{profile_id}")


# ── Internal ───────────────────────────────────────────────────────────────────

def _get_api_key(*, provider: str, provider_api_key_env: str | None) -> str:
    env_var = provider_api_key_env or DEFAULT_PROVIDER_KEY_ENV.get(provider, "LLM_API_KEY")
    key = os.environ.get(env_var, "")
    if not key:
        raise EnvironmentError(
            f"{env_var} environment variable is not set.\n"
            f"Set your {provider} provider API key in this environment variable before running."
        )
    return key
