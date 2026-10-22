import { useEffect, useRef } from "react";

/**
 * Non-overlapping polling (Phase 15, D-10).
 *
 * Calls `fn` every `intervalMs` (default 1000) while `active` is true.
 * Ticks never overlap: a tick that finds a request in flight is skipped.
 * `fn` resolves `"stop"` to end polling (terminal job status) or
 * `"continue"` to keep going. The timer is cleaned up on unmount and the
 * effect is StrictMode-safe (mount → cleanup → mount leaves one timer).
 */
export function usePoll(
  fn: () => Promise<"continue" | "stop">,
  options: { active: boolean; intervalMs?: number },
): void {
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const active = options.active;
  const intervalMs = options.intervalMs ?? 1000;

  useEffect(() => {
    if (!active) {
      return;
    }
    let cancelled = false;
    let inFlight = false;
    let timer: number | undefined;
    const tick = () => {
      if (cancelled || inFlight) {
        return;
      }
      inFlight = true;
      void fnRef
        .current()
        .then((verdict) => {
          if (cancelled) {
            return;
          }
          if (verdict === "stop" && timer !== undefined) {
            window.clearInterval(timer);
            timer = undefined;
          }
        })
        .catch(() => {
          // A failed tick keeps polling; the next tick retries.
        })
        .finally(() => {
          inFlight = false;
        });
    };
    timer = window.setInterval(tick, intervalMs);
    return () => {
      cancelled = true;
      if (timer !== undefined) {
        window.clearInterval(timer);
      }
    };
  }, [active, intervalMs]);
}
