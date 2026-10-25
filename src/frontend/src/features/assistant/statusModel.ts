/**
 * Pure snapshot-to-view mapping for the assistant status panel (Phase 14, D-39).
 *
 * No fetch, no hooks: Phase 15 and vitest import this freely. Numbers go
 * through `i18n/format` (never hand-built `%` strings): `progress_pct`
 * renders via `formatPercent` only when finite, else the holder counts fall
 * back to `done/total` or the bare purpose (a null holder progress never
 * reaches a comparison and is never rendered as a percentage).
 */
import type { Lang } from "../../i18n/format";
import { formatInteger, formatPercent } from "../../i18n/format";
import type { AssistantStatus } from "./types";

export interface StatusView {
  /** Caution left bar exactly when `can_generate` is false. */
  showCautionBar: boolean;
  /** Busy spinner + progress line when the GPU is held. */
  showBusyLine: boolean;
  /** `{purpose} · {progress}` or the bare purpose; null when not busy. */
  busyText: string | null;
  /** The admin hint renders only inside the `<details>` element. */
  showAdminHint: boolean;
}

function progressText(snapshot: AssistantStatus, lang: Lang): string | null {
  const holder = snapshot.gpu.holder;
  const purpose = holder?.purpose ?? snapshot.llm.busy?.purpose ?? null;
  if (purpose === null || purpose === undefined) {
    return null;
  }
  const pct = snapshot.llm.busy?.progress_pct;
  if (typeof pct === "number" && Number.isFinite(pct) && pct >= 0 && pct <= 100) {
    return `${purpose} · ${formatPercent(pct / 100, lang, 0)}`;
  }
  const done = holder?.progress_done;
  const total = holder?.progress_total;
  if (typeof done === "number" && typeof total === "number" && Number.isFinite(done) && Number.isFinite(total)) {
    return `${purpose} · ${formatInteger(done, lang)}/${formatInteger(total, lang)}`;
  }
  return purpose;
}

export function toStatusView(snapshot: AssistantStatus, lang: Lang): StatusView {
  const showBusyLine = snapshot.gpu.state.startsWith("busy_");
  return {
    showCautionBar: !snapshot.can_generate,
    showBusyLine,
    busyText: showBusyLine ? progressText(snapshot, lang) : null,
    showAdminHint: snapshot.message.admin_hint !== null && snapshot.message.admin_hint !== undefined,
  };
}
