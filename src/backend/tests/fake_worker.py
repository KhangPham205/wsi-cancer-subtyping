"""Stand-in worker used to test the dispatcher's process handling.

Behaviour comes from the job spec's ``behavior`` field:
  complete  report progress, then complete
  crash     exit non-zero without recording anything
  sleep     run until killed (for concurrency / shutdown tests)
  stubborn  like sleep, but ignores SIGTERM
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from pathlib import Path

from wsi_ai.workers.job_store import JobStore


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args()
    store = JobStore(args.db)
    job = store.get(args.job_id)
    store.set_worker_pid(job.job_id, os.getpid())
    behavior = job.spec.get("behavior", "complete")
    if behavior == "crash":
        return 3
    if behavior == "stubborn":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        store.update_progress(job.job_id, "ignoring_sigterm", None, None)
    if behavior in ("sleep", "stubborn"):
        while True:
            time.sleep(0.1)
    store.update_progress(job.job_id, "fake_stage", 1, 2)
    time.sleep(float(job.spec.get("duration", 0.2)))
    store.complete(job.job_id, {"fake": True})
    return 0


if __name__ == "__main__":
    sys.exit(main())
