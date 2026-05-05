# Job Agent Multi-Profile

Job Agent Multi-Profile is a local Python application that helps you track job opportunities for multiple career targets (for example LLMOps, DevOps, and Backend) in one run.  

It reads your profile configuration, collects jobs from configured job boards and company career pages, filters relevant roles, and compares results with your previous runs. Only new jobs move forward for skill extraction and learning support. The app then updates a shared Word report with profile-wise sections for job listings, study topics, and interview preparation.

Each profile has its own local history store (`store/<profile_id>/db.json`), so results do not mix across roles. Logs and optional scrape cache files are saved in `logs/`.

To run it locally, you need Python, project dependencies, internet access, and an Anthropic API key (`ANTHROPIC_API_KEY`). Docker is not required for normal usage.

**Provider/model note: this example is configured for Anthropic Claude (default model in config is `claude-sonnet-4-20250514`). The application is configurable for other LLM providers as well, but you must update provider-specific keys, model names, and related configuration manually.**

If using another provider, update these in `config/profiles.yaml`:
- `defaults.provider` (for example `openai`, `gemini`, or custom)
- `defaults.provider_api_key_env` (for example `OPENAI_API_KEY`)
- `defaults.model` (provider-specific model name)

Recommended Python version: `3.12.x`

Install Python on Windows using winget:

`winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements`

Verify installation:

`python --version`

Install all project dependencies (Windows/Linux/macOS):

`python scripts/install_dependencies.py`

This script installs/updates `pip`, `setuptools`, `wheel`, and then installs all libraries from `requirements.txt`.

One-command launcher (checks API key + dependencies, then runs app):

`python run_app.py`

Validate config/prechecks only (without running pipeline):

`python run_app.py --validate-config`

Main command:

`python main.py`

For complete setup, configuration, troubleshooting, and cost guidance, see `USER_GUIDE.docx`.
For a shorter day-to-day reference, see `QUICK_GUIDE.docx`.
