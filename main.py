"""
LLMOps Job Hunter — Multi-Profile Delta Orchestrator
=====================================================
Runs every enabled profile from profiles.yaml in sequence.
Each profile has its own isolated store (no cross-contamination).
All profiles share one living document, each in its own named section.

Daily run behaviour per profile
--------------------------------
  1. Scrape job boards + company career pages
  2. LLM aggregation filter (relevance score + dedup)
  3. Job delta vs profile store → only NEW jobs proceed
  4. Skill extraction on new jobs only
  5. Skill delta → only NEW skill areas generate content
  6. Study guide generation (new skills only)
  7. Interview Q&A generation (new skills only)
  8. Append to document (or create profile block if first time for this profile)

Usage
-----
  python main.py                         # All enabled profiles, delta mode
  python main.py --profiles llmops devops  # Specific profiles only
  python main.py --reset llmops          # Reset one profile's store
  python main.py --reset-all             # Wipe all stores, recreate from scratch
  python main.py --skip-scrape           # Use yesterday's raw cache
  python main.py --config config/profiles.yaml
"""

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from config.loader import load_profiles, profile_store_dir
from agents.scraper_agent import ScraperAgent
from agents.aggregator_agent import AggregatorAgent
from agents.skills_extractor import SkillsExtractorAgent
from agents.study_guide_agent import StudyGuideAgent
from agents.interview_prep_agent import InterviewPrepAgent
from output.profile_writer import ProfileWriter
from output.profile_delta_writer import ProfileDeltaWriter
from store.job_store import JobStore

# ── Logging ────────────────────────────────────────────────────────────────────
Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(f"logs/run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
    ],
)
log = logging.getLogger("orchestrator")

# One raw cache file per profile (keyed by profile_id)
def raw_cache_path(profile_id: str) -> Path:
    return Path(f"logs/{profile_id}_raw_cache.json")

# The single shared living document
def living_doc_path(cfg: dict) -> Path:
    return Path(cfg["output_dir"]) / cfg["output_filename"]


def _empty_result(cfg: dict) -> dict:
    """Return a consistent empty result payload for a profile."""
    return {
        "profile_id": cfg["profile_id"],
        "label": cfg["profile_label"],
        "new_jobs": [],
        "new_skills": [],
        "new_topics": [],
        "new_qa": [],
        "all_filtered": [],
        "is_first_run": cfg.get("is_first_run", False),
        "error": None,
    }


def _validate_shared_output(profiles_cfg: list[dict]):
    """Ensure every selected profile points to the same shared output file."""
    expected = (profiles_cfg[0]["output_dir"], profiles_cfg[0]["output_filename"])
    mismatches = [
        p["profile_id"]
        for p in profiles_cfg
        if (p["output_dir"], p["output_filename"]) != expected
    ]
    if mismatches:
        raise ValueError(
            "All selected profiles must share the same output document. "
            f"Mismatched profile IDs: {mismatches}"
        )


# ── Per-profile pipeline ───────────────────────────────────────────────────────

async def run_profile(cfg: dict, store: JobStore, use_cache: bool) -> dict:
    """
    Execute the full delta pipeline for a single profile.
    Returns a summary dict of what changed.
    """
    pid   = cfg["profile_id"]
    label = cfg["profile_label"]
    log.info("")
    log.info("╔" + "═" * 58 + "╗")
    log.info(f"║  PROFILE: {label:<47}║")
    log.info("╚" + "═" * 58 + "╝")

    # Print store state
    if store.all_runs:
        last = store.all_runs[-1]
        log.info(
            f"  History: {len(store.all_runs)} runs | "
            f"{store.total_jobs} jobs | {store.total_skills} skills | "
            f"Last: {last['date']} (+{last['new_jobs']}j +{last['new_skills']}s)"
        )
    else:
        log.info("  First run for this profile")

    # ── Step 1: Scrape ────────────────────────────────────────────────────────
    cache = raw_cache_path(pid)
    if use_cache and cache.exists():
        log.info(f"  [1] Loading raw jobs from cache: {cache}")
        raw_jobs = json.loads(cache.read_text())
    else:
        log.info(f"  [1] Scraping for: {cfg['role_title']}")
        agent = ScraperAgent(cfg)
        raw_jobs = await agent.run()
        cache.write_text(json.dumps(raw_jobs, indent=2, ensure_ascii=False))
        log.info(f"       {len(raw_jobs)} raw jobs scraped")

    # ── Step 2: Aggregate + job delta ─────────────────────────────────────────
    log.info(f"  [2] Aggregating + job delta")
    filtered = AggregatorAgent(cfg).run(raw_jobs)
    log.info(f"       {len(filtered)} relevant after LLM filter")

    new_jobs, seen_jobs = store.compute_job_delta(filtered)

    if not new_jobs:
        log.info(f"  ✓  No new jobs for this profile today")
        return {
            "profile_id": pid,
            "label": label,
            "new_jobs": [],
            "new_skills": [],
            "new_topics": [],
            "new_qa": [],
            "all_filtered": filtered,
            "is_first_run": store.is_first_run(),
            "error": None,
        }

    # ── Step 3: Skill extraction + skill delta ────────────────────────────────
    log.info(f"  [3] Extracting skills from {len(new_jobs)} new JDs")
    skills_data = SkillsExtractorAgent(cfg).run(new_jobs)
    new_skills, _ = store.compute_skill_delta(skills_data)
    log.info(f"       {len(new_skills)} new skill areas")

    # ── Steps 4 & 5: Generate content for new skills only ─────────────────────
    new_topics, new_qa_sections = [], []

    if new_skills:
        log.info(f"  [4] Study guide for {len(new_skills)} new skills")
        guide = StudyGuideAgent(cfg).run({"skills": new_skills})
        new_topics = guide.get("topics", [])
        for t in new_topics:
            store.persist_topic(t)

        log.info(f"  [5] Interview Q&A for {len(new_skills)} new skills")
        qa = InterviewPrepAgent(cfg).run({"skills": new_skills})
        new_qa_sections = qa.get("sections", [])
        for s in new_qa_sections:
            store.persist_qa(s)
    else:
        log.info(f"  [4/5] No new skills — skipping content generation")

    return {
        "profile_id":     pid,
        "label":          label,
        "new_jobs":       new_jobs,
        "new_skills":     new_skills,
        "new_topics":     new_topics,
        "new_qa":         new_qa_sections,
        "all_filtered":   filtered,
        "is_first_run":   store.is_first_run(),
        "error":          None,
    }


# ── Document step ──────────────────────────────────────────────────────────────

def update_document(results: list[dict], profiles_cfg: list[dict]) -> Path:
    """
    After all profiles have run, update the shared document:
      - If document doesn't exist → create it, write first profile with content
      - For each profile with new content:
        - If profile block doesn't exist in doc → append new profile block
        - If profile block exists → delta-append within it
    """
    log.info("")
    log.info("─" * 60)
    log.info("STEP: Updating shared document")
    log.info("─" * 60)

    # Find the shared doc path from any profile config (all share the same)
    cfg0 = profiles_cfg[0]
    doc_path = living_doc_path(cfg0)
    doc_exists = doc_path.exists()

    for result in results:
        pid   = result["profile_id"]
        label = result["label"]
        if result.get("error"):
            log.warning(f"  [{label}] Skipping document update due to profile error")
            continue
        # Find the config for this profile
        cfg = next(c for c in profiles_cfg if c["profile_id"] == pid)

        new_jobs      = result.get("new_jobs", [])
        new_topics    = result.get("new_topics", [])
        new_qa        = result.get("new_qa", [])
        all_filtered  = result.get("all_filtered", [])
        is_first_run  = result.get("is_first_run", False)

        # Nothing to write for this profile
        if not isinstance(new_jobs, list):
            continue
        if not new_jobs and not new_topics and not new_qa:
            log.info(f"  [{label}] No new content — skipping")
            continue

        guide = {"topics": new_topics}
        qa    = {"sections": new_qa}
        writer = ProfileWriter(cfg)
        delta  = ProfileDeltaWriter(cfg)

        if not doc_exists:
            # Very first run ever — create the document with this profile's block
            log.info(f"  [{label}] Creating new document with first profile block")
            out_path = writer.create_document(all_filtered, guide, qa)
            doc_path = out_path
            doc_exists = True

        elif is_first_run or not _profile_block_exists(doc_path, label):
            # Document exists but this profile has never been added
            log.info(f"  [{label}] First run for this profile — appending new profile block")
            writer.append_profile_block(doc_path, all_filtered, guide, qa)

        else:
            # Normal delta append within existing profile block
            log.info(f"  [{label}] Appending delta: {len(new_jobs)}j {len(new_topics)}t {len(new_qa)}q")
            delta.append(
                new_jobs=new_jobs,
                new_topics=new_topics,
                new_qa_sections=new_qa,
                doc_path=doc_path,
            )

    log.info(f"  Document: {doc_path.resolve()}")
    return doc_path


def _profile_block_exists(doc_path: Path, label: str) -> bool:
    """Check whether a profile block is already present in the document."""
    try:
        from docx import Document as DocxDoc
        from output.profile_writer import profile_anchor
        doc = DocxDoc(str(doc_path))
        anchor = profile_anchor(label)
        return any(p.text.strip() == anchor for p in doc.paragraphs)
    except Exception as exc:
        log.warning(
            f"Could not verify profile block anchor for '{label}' in '{doc_path}': {exc}"
        )
        return False


# ── Main ───────────────────────────────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="Multi-Profile Job Hunter")
    parser.add_argument("--config",      default="config/profiles.yaml")
    parser.add_argument("--profiles",    nargs="+", help="Run only these profile IDs")
    parser.add_argument("--reset",       nargs="+", metavar="PROFILE_ID",
                        help="Reset store for specific profile(s) before running")
    parser.add_argument("--reset-all",   action="store_true",
                        help="Reset ALL profile stores before running")
    parser.add_argument("--skip-scrape", action="store_true",
                        help="Use cached raw scrape results")
    args = parser.parse_args()

    # Load all enabled profiles
    all_profiles = load_profiles(args.config)

    # Filter to requested profiles if --profiles was given
    if args.profiles:
        all_profiles = [p for p in all_profiles if p["profile_id"] in args.profiles]
        if not all_profiles:
            log.error(f"No matching profiles found for: {args.profiles}")
            sys.exit(1)

    # Validate shared output for the final selected profile set.
    _validate_shared_output(all_profiles)

    log.info(f"Running {len(all_profiles)} profile(s): {[p['profile_id'] for p in all_profiles]}")

    # ── Handle resets ─────────────────────────────────────────────────────────
    if args.reset_all:
        for cfg in all_profiles:
            store_dir = profile_store_dir(cfg["profile_id"])
            db = store_dir / "db.json"
            if db.exists():
                db.unlink()
                log.info(f"  Reset store: {cfg['profile_id']}")
        # Also remove the shared document so it gets recreated fresh
        doc_path = living_doc_path(all_profiles[0])
        if doc_path.exists():
            doc_path.unlink()
            log.info(f"  Removed existing document: {doc_path}")

    if args.reset:
        for pid in args.reset:
            store_dir = profile_store_dir(pid)
            db = store_dir / "db.json"
            if db.exists():
                db.unlink()
                log.info(f"  Reset store: {pid}")

    # ── Run each profile ──────────────────────────────────────────────────────
    profile_stores: dict[str, JobStore] = {}
    for cfg in all_profiles:
        profile_stores[cfg["profile_id"]] = JobStore(
            profile_id=cfg["profile_id"],
            store_dir=cfg["store_dir"],
        )

    results = []
    for cfg in all_profiles:
        store = profile_stores[cfg["profile_id"]]
        try:
            result = await run_profile(cfg, store, use_cache=args.skip_scrape)
        except Exception:
            log.exception(f"[{cfg['profile_label']}] Profile pipeline failed")
            result = _empty_result(cfg)
            result["error"] = "pipeline_failed"
        results.append(result)

    # ── Update document ───────────────────────────────────────────────────────
    try:
        out_path = update_document(results, all_profiles)
    except Exception:
        log.exception("Document update failed; profile store changes will still be saved")
        out_path = living_doc_path(all_profiles[0])

    # ── Persist all store updates ─────────────────────────────────────────────
    for result in results:
        pid = result["profile_id"]
        store = profile_stores[pid]
        new_jobs   = result.get("new_jobs", [])
        new_skills = result.get("new_skills", [])
        if isinstance(new_jobs, list) and (new_jobs or new_skills):
            store.persist_new_jobs(new_jobs if isinstance(new_jobs, list) else [])
            store.persist_new_skills(new_skills if isinstance(new_skills, list) else [])
            store.log_run(
                new_jobs=len(new_jobs) if isinstance(new_jobs, list) else 0,
                new_skills=len(new_skills) if isinstance(new_skills, list) else 0,
                doc_path=str(out_path),
            )
            store.save()

    # ── Final summary ─────────────────────────────────────────────────────────
    log.info("")
    log.info("═" * 60)
    log.info("RUN COMPLETE")
    log.info("═" * 60)
    for r in results:
        nj = len(r["new_jobs"]) if isinstance(r.get("new_jobs"), list) else 0
        ns = len(r["new_skills"]) if isinstance(r.get("new_skills"), list) else 0
        nt = len(r.get("new_topics", []))
        nq = len(r.get("new_qa", []))
        store = profile_stores[r["profile_id"]]
        if r.get("error"):
            status = "FAILED"
        else:
            status = f"+{nj}j +{ns}s +{nt}t +{nq}q" if (nj or ns) else "no changes"
        log.info(
            f"  {r['label']:<35}  {status:<20}  "
            f"(total: {store.total_jobs}j {store.total_skills}s)"
        )
    log.info(f"  Document → {out_path.resolve()}")
    log.info("═" * 60)


if __name__ == "__main__":
    asyncio.run(main())
