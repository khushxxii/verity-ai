"""Runs the scheduled tasks inside the API process when JOB_RUNNER=thread."""

import threading
import time

from verity.jobs.celery_app import celery_app
from verity.logs import get_logger

logger = get_logger(__name__)


def start_periodic_tasks() -> None:
    threading.Thread(target=_loop, name="periodic", daemon=True).start()


def _loop() -> None:
    due = {name: 0.0 for name in celery_app.conf.beat_schedule}
    while True:
        for name, entry in celery_app.conf.beat_schedule.items():
            if time.monotonic() < due[name]:
                continue
            due[name] = time.monotonic() + entry["schedule"]
            try:
                celery_app.tasks[entry["task"]].apply(throw=True)
            except Exception:
                logger.exception("periodic_task_failed", task=entry["task"])
        time.sleep(15)
