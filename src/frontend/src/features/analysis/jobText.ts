import { en } from "../../i18n";
import type { MessageKey, TranslateFn } from "../../i18n";
import type { JobInfo } from "../../services/api";

/** Seconds since the job started (`started_at`, else `created_at`); null when the timestamp is missing. */
export function jobElapsedSeconds(job: JobInfo): number | null {
  const start = Date.parse(job.started_at ?? job.created_at);
  if (Number.isNaN(start)) {
    return null;
  }
  return Math.max(0, (Date.now() - start) / 1000);
}

/** Linear ETA from the finished fraction; null unless progress is genuinely partial. */
export function jobEtaSeconds(job: JobInfo, elapsedSeconds: number): number | null {
  const done = job.progress_done ?? 0;
  const total = job.progress_total ?? 0;
  if (total <= 0 || done <= 0 || done >= total || elapsedSeconds <= 0) {
    return null;
  }
  return (elapsedSeconds / done) * (total - done);
}

export function formatDuration(totalSeconds: number, t: TranslateFn): string {
  const whole = Math.max(0, Math.floor(totalSeconds));
  if (whole < 60) {
    return t("analysis.job.duration.s", { n: whole });
  }
  const minutes = Math.floor(whole / 60);
  if (minutes < 60) {
    return t("analysis.job.duration.min", { m: minutes, s: whole % 60 });
  }
  return t("analysis.job.duration.hour", { h: Math.floor(minutes / 60), m: minutes % 60 });
}

/** Friendly failed-job message keyed by `error_code`; the raw code and message stay in a `<details>`. */
export function jobErrorMessage(job: JobInfo, t: TranslateFn): string {
  const code = job.error_code ?? "";
  const key = `analysis.job.error.${code}`;
  if (Object.prototype.hasOwnProperty.call(en, key)) {
    return t(key as MessageKey);
  }
  return t("analysis.job.error_other", { code });
}
