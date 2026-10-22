"""Lease drivers over the real :class:`GpuLease` for arbitration tests (D-17).

Two modes, run as ``python -m wsi_ai.testing.lease_scripts <mode> ...``:

* ``hold`` — acquire the lease as a ``job`` or ``cli`` holder, keep it for
  ``--seconds`` while refreshing the sidecar progress, then release.  Used
  to stage a live CLI holder for lane-claim tests.
* ``batch`` — behave like a cooperative batch CLI: hold the lease as a
  ``cli`` holder over ``--slides`` fake slides of ``--slide-seconds`` each,
  calling :meth:`PriorityYielder.maybe_yield` at every slide boundary.  Used
  to prove a yield hands the GPU to a queued high-priority job.

Stdout is one JSON summary object; failures print one JSON object on stderr
with an ``error_code`` (scripts match on the code, never on the number).
Exit codes follow the Phase 5 table: 5 for ``gpu_busy``, 2 for usage errors.

Stdlib only at import; ``batch`` imports :mod:`wsi_ai.runtime.lease_yield`
lazily at call time so this module stays importable before Task 3 lands it.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any


def _fail(error_code: str, message: str, *, exit_code: int) -> int:
    print(json.dumps({"error_code": error_code, "message": message}), file=sys.stderr)
    return exit_code


def cmd_hold(args: argparse.Namespace) -> int:
    from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease

    lock = Path(args.lock)
    if not lock.is_absolute():
        return _fail("path_config", "the lock path must be absolute.", exit_code=2)
    lease = GpuLease(
        lock, holder_kind=args.kind, holder_id=args.holder_id, purpose=args.purpose
    )
    try:
        lease.acquire(timeout_s=args.wait_s)
    except GpuBusyError as exc:
        return _fail("gpu_busy", str(exc), exit_code=5)
    started = time.monotonic()
    try:
        deadline = started + max(0.0, args.seconds)
        while time.monotonic() < deadline:
            lease.update_holder(
                progress={"done": round(time.monotonic() - started, 2), "total": args.seconds}
            )
            time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
    finally:
        lease.release()
    print(
        json.dumps(
            {
                "mode": "hold",
                "holder_kind": args.kind,
                "holder_id": args.holder_id,
                "held_s": round(time.monotonic() - started, 2),
                "lock": str(lock),
            }
        )
    )
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    try:
        from wsi_ai.runtime.lease_yield import PriorityYielder, YieldPolicy
    except ImportError as exc:
        return _fail("internal_error", f"lease_yield is unavailable: {exc}", exit_code=5)
    from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease

    lock = Path(args.lock)
    if not lock.is_absolute():
        return _fail("path_config", "the lock path must be absolute.", exit_code=2)
    jobs_db: Path | None = None
    if args.jobs_db is not None:
        jobs_db = Path(args.jobs_db)
        if not jobs_db.is_absolute():
            return _fail("path_config", "the jobs DB path must be absolute.", exit_code=2)
    lease = GpuLease(
        lock, holder_kind="cli", holder_id=args.holder_id, purpose="prepare_features"
    )
    try:
        lease.acquire(timeout_s=args.wait_s)
    except GpuBusyError as exc:
        return _fail("gpu_busy", str(exc), exit_code=5)
    yielder = PriorityYielder(
        lease,
        jobs_db,
        YieldPolicy(
            min_priority=args.yield_min_priority,
            poll_s=min(0.2, args.slide_seconds),
            max_yield_s=args.max_yield_s,
            reacquire_timeout_s=args.reacquire_timeout_s,
        ),
    )
    events: list[dict[str, Any]] = []
    started = time.monotonic()
    try:
        for index in range(1, args.slides + 1):
            lease.update_holder(progress={"done": index - 1, "total": args.slides})
            time.sleep(max(0.0, args.slide_seconds))
            event = yielder.maybe_yield(boundary=f"slide {index}/{args.slides}")
            if event is not None:
                events.append(
                    {
                        "boundary": event.boundary,
                        "outcome": event.outcome,
                        "reason": event.reason,
                        "waited_job_ids": list(event.waited_job_ids),
                        "timed_out": event.timed_out,
                    }
                )
    finally:
        lease.release()
    print(
        json.dumps(
            {
                "mode": "batch",
                "slides": args.slides,
                "events": events,
                "elapsed_s": round(time.monotonic() - started, 2),
                "lock": str(lock),
            }
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m wsi_ai.testing.lease_scripts")
    sub = parser.add_subparsers(dest="mode", required=True)

    hold = sub.add_parser("hold", help="hold the GPU lease for N seconds")
    hold.add_argument("--seconds", type=float, required=True)
    hold.add_argument("--kind", choices=("job", "cli"), default="cli")
    hold.add_argument("--holder-id", default="lease-scripts-hold")
    hold.add_argument("--purpose", default="lease-scripts")
    hold.add_argument("--lock", required=True)
    hold.add_argument("--wait-s", type=float, default=30.0)

    batch = sub.add_parser("batch", help="cooperative fake batch CLI with per-slide yield")
    batch.add_argument("--slides", type=int, required=True)
    batch.add_argument("--slide-seconds", type=float, default=0.2)
    batch.add_argument("--jobs-db", default=None)
    batch.add_argument("--holder-id", default="lease-scripts-batch")
    batch.add_argument("--lock", required=True)
    batch.add_argument("--wait-s", type=float, default=30.0)
    batch.add_argument("--yield-min-priority", type=int, default=10)
    batch.add_argument("--max-yield-s", type=float, default=60.0)
    batch.add_argument("--reacquire-timeout-s", type=float, default=60.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.mode == "hold":
        return cmd_hold(args)
    if args.mode == "batch":
        return cmd_batch(args)
    return _fail("internal_error", f"unknown mode {args.mode!r}.", exit_code=2)


if __name__ == "__main__":
    sys.exit(main())
