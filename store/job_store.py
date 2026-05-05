"""
store/job_store.py
===================
Profile-scoped persistent store. Each profile (llmops, devops, microservices…)
gets its own isolated db.json under store/<profile_id>/db.json.

This means:
  - A job seen in the LLMOps profile is NOT considered "seen" for DevOps.
  - Skills, topics, and Q&A are fully isolated per profile.
  - You can reset one profile without touching others.

Schema (per profile file)
-------------------------
{
  "profile_id": "llmops",
  "jobs":        { "<fingerprint>": { ...job fields, first_seen, last_seen } },
  "skills":      { "<norm_key>":    { ...skill fields, first_seen, last_seen } },
  "skill_topics":{ "<norm_key>":    { ...study guide topic } },
  "skill_qa":    { "<norm_key>":    { ...interview Q&A section } },
  "runs": [
    { "date", "timestamp", "new_jobs", "new_skills", "document_path" }
  ]
}
"""

import hashlib
import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

log = logging.getLogger("job_store")


class JobStore:

    def __init__(self, profile_id: str, store_dir: str = None):
        """
        profile_id : slug like "llmops", "devops" — used for the store dir name
        store_dir  : override store directory (defaults to store/<profile_id>)
        """
        self.profile_id = profile_id
        dir_path = Path(store_dir) if store_dir else Path(f"store/{profile_id}")
        dir_path.mkdir(parents=True, exist_ok=True)
        self._db_path = dir_path / "db.json"
        self._db = self._load()

    # ── Persistence ────────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if self._db_path.exists():
            try:
                data = json.loads(self._db_path.read_text())
                log.info(
                    f"[{self.profile_id}] Store loaded: "
                    f"{len(data.get('jobs', {}))} jobs, "
                    f"{len(data.get('skills', {}))} skills, "
                    f"{len(data.get('runs', []))} runs"
                )
                return data
            except Exception as e:
                log.warning(f"[{self.profile_id}] Could not load store ({e}), starting fresh")
        return {
            "profile_id":    self.profile_id,
            "jobs":          {},
            "skills":        {},
            "skill_topics":  {},
            "skill_qa":      {},
            "runs":          [],
        }

    def save(self):
        tmp_path = self._db_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(self._db, indent=2, ensure_ascii=False))
        tmp_path.replace(self._db_path)
        log.info(f"[{self.profile_id}] Store saved → {self._db_path}")

    # ── Job delta ──────────────────────────────────────────────────────────────

    def compute_job_delta(self, incoming: list[dict]) -> tuple[list[dict], list[dict]]:
        """Split incoming jobs into (new_jobs, seen_jobs)."""
        today = date.today().isoformat()
        new_jobs, seen_jobs = [], []
        for job in incoming:
            jid = _job_id(job)
            if jid in self._db["jobs"]:
                self._db["jobs"][jid]["last_seen"] = today
                seen_jobs.append(job)
            else:
                new_jobs.append(job)
        log.info(f"[{self.profile_id}] Job delta: {len(new_jobs)} new, {len(seen_jobs)} known")
        return new_jobs, seen_jobs

    def persist_new_jobs(self, new_jobs: list[dict]):
        today = date.today().isoformat()
        for job in new_jobs:
            jid = _job_id(job)
            self._db["jobs"][jid] = {**job, "first_seen": today, "last_seen": today}
        log.info(f"[{self.profile_id}] Persisted {len(new_jobs)} new jobs")

    # ── Skill delta ────────────────────────────────────────────────────────────

    def compute_skill_delta(self, incoming_skills: dict) -> tuple[list[dict], list[dict]]:
        """Split skills into (new_skills, known_skills). Updates frequency for known."""
        today = date.today().isoformat()
        new_skills, known_skills = [], []
        imp_rank = {"critical": 0, "high": 1, "medium": 2}

        for skill in incoming_skills.get("skills", []):
            name = (skill.get("name") or "").strip()
            if not name:
                log.warning(f"[{self.profile_id}] Skipping malformed skill entry without a name")
                continue
            key = _skill_key(name)
            if key in self._db["skills"]:
                stored = self._db["skills"][key]
                stored["frequency"] = stored.get("frequency", 1) + skill.get("frequency", 1)
                stored["last_seen"] = today
                # Upgrade importance if it has risen
                if imp_rank.get(skill.get("importance", "medium"), 2) < imp_rank.get(stored.get("importance", "medium"), 2):
                    stored["importance"] = skill["importance"]
                    log.info(f"[{self.profile_id}] Skill importance upgraded: {skill['name']} → {skill['importance']}")
                known_skills.append(skill)
            else:
                new_skills.append(skill)

        log.info(f"[{self.profile_id}] Skill delta: {len(new_skills)} new, {len(known_skills)} known")
        return new_skills, known_skills

    def persist_new_skills(self, new_skills: list[dict]):
        today = date.today().isoformat()
        for skill in new_skills:
            name = (skill.get("name") or "").strip()
            if not name:
                continue
            key = _skill_key(name)
            self._db["skills"][key] = {**skill, "first_seen": today, "last_seen": today}
        log.info(f"[{self.profile_id}] Persisted {len(new_skills)} new skills")

    # ── Topic / Q&A persistence ────────────────────────────────────────────────

    def is_topic_known(self, skill_name: str) -> bool:
        return _skill_key(skill_name) in self._db["skill_topics"]

    def is_qa_known(self, skill_name: str) -> bool:
        return _skill_key(skill_name) in self._db["skill_qa"]

    def persist_topic(self, topic: dict):
        self._db["skill_topics"][_skill_key(topic.get("name", ""))] = topic

    def persist_qa(self, section: dict):
        self._db["skill_qa"][_skill_key(section.get("topic", ""))] = section

    # ── Run log ────────────────────────────────────────────────────────────────

    def log_run(self, *, new_jobs: int, new_skills: int, doc_path: str):
        self._db["runs"].append({
            "date":          date.today().isoformat(),
            "timestamp":     datetime.now(timezone.utc).isoformat(),
            "new_jobs":      new_jobs,
            "new_skills":    new_skills,
            "document_path": doc_path,
        })

    # ── Queries ────────────────────────────────────────────────────────────────

    @property
    def total_jobs(self) -> int:
        return len(self._db["jobs"])

    @property
    def total_skills(self) -> int:
        return len(self._db["skills"])

    @property
    def all_runs(self) -> list[dict]:
        return self._db["runs"]

    def is_first_run(self) -> bool:
        return len(self._db["runs"]) == 0

    def get_document_path(self) -> str | None:
        """Return the most recent document path that still exists on disk."""
        for run in reversed(self._db["runs"]):
            p = run.get("document_path")
            if p and Path(p).exists():
                return p
        return None


# ── Helpers ────────────────────────────────────────────────────────────────────

def _job_id(job: dict) -> str:
    url = (job.get("url") or "").strip().rstrip("/").lower()
    if url and "example.com" not in url:
        return hashlib.sha1(url.encode()).hexdigest()[:16]
    company = re.sub(r"\W+", "", (job.get("company") or "").lower())
    title   = re.sub(r"\W+", "", (job.get("title")   or "").lower())
    location = re.sub(r"\W+", "", (job.get("location") or "").lower())
    source = re.sub(r"\W+", "", (job.get("source") or "").lower())
    return hashlib.sha1(f"{company}::{title}::{location}::{source}".encode()).hexdigest()[:16]


def _skill_key(name: str) -> str:
    return re.sub(r"\W+", "_", name.strip().lower()).strip("_")
