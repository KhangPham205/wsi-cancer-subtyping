import { describe, expect, it } from "vitest";
import type { Lang } from "../../i18n/format";
import { snapshotFor } from "./fixtures";
import { toStatusView } from "./statusModel";

describe("toStatusView", () => {
  const lang: Lang = "en";

  it("ready snapshot: no bar, no busy line, no admin hint", () => {
    expect(toStatusView(snapshotFor(), lang)).toEqual({
      showCautionBar: false,
      showBusyLine: false,
      busyText: null,
      showAdminHint: false,
    });
  });

  it("blocked snapshot: caution bar, message text untouched", () => {
    const view = toStatusView(
      snapshotFor({
        can_generate: false,
        reasons: ["llm_unavailable"],
        message: { key: "assistant.status.server_unreachable", text: "Down.", unverified: false, admin_hint: null },
      }),
      lang,
    );
    expect(view.showCautionBar).toBe(true);
    expect(view.showBusyLine).toBe(false);
  });

  it("busy with finite progress_pct renders a percentage", () => {
    const view = toStatusView(
      snapshotFor({
        gpu: {
          state: "busy_cli",
          holder: { kind: "cli", purpose: "batch_features", job_type: null, stage: null, progress_done: 12, progress_total: 150 },
        },
        llm: {
          provider: "ollama",
          model: "qwen2.5:7b-instruct-q4_K_M",
          state: "busy_gpu",
          digest_pinned: null,
          digest_installed: null,
          server_version: null,
          loaded: false,
          size_vram: null,
          other_models_loaded: 0,
          busy: { purpose: "batch_features", job_type: null, stage: null, progress_pct: 8 },
        },
        message: { key: "assistant.status.busy_gpu", text: "Queued.", unverified: false, admin_hint: null },
      }),
      lang,
    );
    expect(view.showBusyLine).toBe(true);
    expect(view.busyText).toBe("batch_features · 8%");
  });

  it("busy without progress_pct falls back to done/total", () => {
    const view = toStatusView(
      snapshotFor({
        gpu: {
          state: "busy_cli",
          holder: { kind: "cli", purpose: "batch_features", job_type: null, stage: null, progress_done: 12, progress_total: 150 },
        },
        llm: {
          provider: "ollama",
          model: "qwen2.5:7b-instruct-q4_K_M",
          state: "busy_gpu",
          digest_pinned: null,
          digest_installed: null,
          server_version: null,
          loaded: false,
          size_vram: null,
          other_models_loaded: 0,
          busy: { purpose: "batch_features", job_type: null, stage: null, progress_pct: null },
        },
        message: { key: "assistant.status.busy_gpu", text: "Queued.", unverified: false, admin_hint: null },
      }),
      lang,
    );
    expect(view.busyText).toBe("batch_features · 12/150");
  });

  it("busy with null holder progress renders the bare purpose", () => {
    const view = toStatusView(
      snapshotFor({
        gpu: {
          state: "busy_torch_job",
          holder: { kind: "job", purpose: "inference", job_type: "inference", stage: null, progress_done: null, progress_total: null },
        },
        llm: {
          provider: "ollama",
          model: "qwen2.5:7b-instruct-q4_K_M",
          state: "busy_gpu",
          digest_pinned: null,
          digest_installed: null,
          server_version: null,
          loaded: false,
          size_vram: null,
          other_models_loaded: 0,
          busy: { purpose: "inference", job_type: "inference", stage: null, progress_pct: null },
        },
        message: { key: "assistant.status.busy_gpu", text: "Queued.", unverified: false, admin_hint: null },
      }),
      lang,
    );
    expect(view.busyText).toBe("inference");
  });

  it("admin hint shows only when the message carries one", () => {
    const withHint = toStatusView(
      snapshotFor({
        message: { key: "assistant.status.model_missing", text: "Missing.", unverified: false, admin_hint: "ollama pull qwen2.5:7b-instruct-q4_K_M" },
      }),
      lang,
    );
    expect(withHint.showAdminHint).toBe(true);
    expect(toStatusView(snapshotFor(), lang).showAdminHint).toBe(false);
  });
});
