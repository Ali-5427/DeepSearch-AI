"""
Auto-trainer: runs every 6 hours, checks for 500 new quality interactions,
and triggers fine-tuning if threshold is met.
"""
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import schedule
import time

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from adaptive_learning.collector import InteractionCollector
from adaptive_learning.dataset_builder import export_training_data

BASE_DIR = Path(__file__).parent.parent
MODELS_DIR = BASE_DIR / "models"
CURRENT_MODEL_DIR = MODELS_DIR / "current"
ARCHIVE_MODEL_DIR = MODELS_DIR / "archive"
TRAINING_LOG_PATH = BASE_DIR / "data" / "training_log.jsonl"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [AUTO_TRAINER] %(levelname)s — %(message)s"
)
logger = logging.getLogger(__name__)

collector = InteractionCollector()

# Track last training timestamp
last_training_timestamp = None
REQUIRED_NEW_INTERACTIONS = 500
CHECK_INTERVAL_HOURS = 6


def get_last_training_time() -> str:
    """Get the timestamp of the last training event from SQLite."""
    db_path = BASE_DIR / "memory" / "interactions.db"
    if not db_path.exists():
        return (datetime.utcnow() - timedelta(days=30)).isoformat()

    conn = sqlite3.connect(str(db_path))
    try:
        cursor = conn.execute("""
            SELECT created_at FROM training_events
            ORDER BY created_at DESC LIMIT 1
        """)
        row = cursor.fetchone()
        if row:
            return row[0]
        return (datetime.utcnow() - timedelta(days=30)).isoformat()
    finally:
        conn.close()


def archive_current_model():
    """Move current model to archive with timestamp."""
    if CURRENT_MODEL_DIR.exists() and any(CURRENT_MODEL_DIR.iterdir()):
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        archive_path = ARCHIVE_MODEL_DIR / f"model_{timestamp}"
        shutil.copytree(str(CURRENT_MODEL_DIR), str(archive_path))
        logger.info(f"Archived current model to {archive_path}")


def run_fine_tuning() -> bool:
    """Run fine-tuning subprocess."""
    fine_tune_script = BASE_DIR / "fine_tune.py"

    if not fine_tune_script.exists():
        logger.warning("fine_tune.py not found. Skipping fine-tuning subprocess.")
        # Create placeholder result
        return False

    try:
        logger.info("Starting fine-tuning subprocess...")
        result = subprocess.run(
            [sys.executable, str(fine_tune_script)],
            capture_output=True,
            text=True,
            timeout=7200  # 2 hour timeout
        )

        if result.returncode == 0:
            logger.info("Fine-tuning completed successfully.")
            logger.info(f"Output: {result.stdout[-500:]}")
            return True
        else:
            logger.error(f"Fine-tuning failed with code {result.returncode}")
            logger.error(f"Error: {result.stderr[-500:]}")
            return False

    except subprocess.TimeoutExpired:
        logger.error("Fine-tuning timed out after 2 hours.")
        return False
    except Exception as e:
        logger.error(f"Fine-tuning subprocess error: {e}")
        return False


def log_training_event(success: bool, interactions_count: int, model_path: str = ""):
    """Log training event to database."""
    event_type = "fine_tune_success" if success else "fine_tune_failed"
    notes = f"Triggered at {datetime.utcnow().isoformat()} with {interactions_count} interactions"

    collector.log_training_event(
        event_type=event_type,
        interactions_count=interactions_count,
        model_path=model_path,
        notes=notes
    )

    # Also write to training log file
    import json
    os.makedirs(str(TRAINING_LOG_PATH.parent), exist_ok=True)
    with open(str(TRAINING_LOG_PATH), "a") as f:
        f.write(json.dumps({
            "timestamp": datetime.utcnow().isoformat(),
            "event": event_type,
            "interactions": interactions_count,
            "model_path": model_path,
            "notes": notes
        }) + "\n")


def check_and_train():
    """Check if training conditions are met and trigger if so."""
    logger.info("Checking training conditions...")

    last_training = get_last_training_time()
    new_count = collector.get_interactions_count_since(last_training)

    logger.info(f"New quality interactions since last training: {new_count}/{REQUIRED_NEW_INTERACTIONS}")

    if new_count < REQUIRED_NEW_INTERACTIONS:
        logger.info(f"Not enough new interactions. Need {REQUIRED_NEW_INTERACTIONS - new_count} more.")
        return

    logger.info(f"Threshold reached! Starting training pipeline with {new_count} interactions.")

    # Step 1: Export training data
    example_count = export_training_data(min_quality=0.7)
    logger.info(f"Exported {example_count} training examples.")

    if example_count < 100:
        logger.warning("Too few training examples. Skipping fine-tuning.")
        return

    # Step 2: Archive current model
    archive_current_model()

    # Step 3: Run fine-tuning
    success = run_fine_tuning()

    # Step 4: Log training event
    model_path = str(CURRENT_MODEL_DIR) if success else ""
    log_training_event(success, new_count, model_path)

    if success:
        logger.info("Training pipeline completed. New model deployed.")
    else:
        logger.error("Training pipeline failed. Previous model retained.")


def start_scheduler():
    """Start the scheduled training checker."""
    logger.info(f"Auto-trainer started. Checking every {CHECK_INTERVAL_HOURS} hours.")

    # Run immediately on start
    check_and_train()

    # Schedule recurring checks
    schedule.every(CHECK_INTERVAL_HOURS).hours.do(check_and_train)

    while True:
        schedule.run_pending()
        time.sleep(60)  # Check every minute


if __name__ == "__main__":
    start_scheduler()
