import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
import { en } from "../../i18n";
import { findForbidden } from "../../test/safetyTerms";
import { AssistantStatusPanel } from "./AssistantStatusPanel";
import { snapshotFor } from "./fixtures";
import type { AssistantStatus } from "./types";

function stubSnapshot(snapshot: AssistantStatus): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify(snapshot), { status: 200, headers: { "Content-Type": "application/json" } }),
      ),
    ),
  );
}

const CASES: Array<{ key: string; snapshot: AssistantStatus }> = [
  { key: "assistant.status.server_unreachable", snapshot: snapshotFor({ can_generate: false, reasons: ["llm_unavailable"], message: { key: "assistant.status.server_unreachable", text: "Service not running.", unverified: false, admin_hint: null } }) },
  { key: "assistant.status.unsupported_version", snapshot: snapshotFor({ can_generate: false, reasons: ["llm_unsupported_version"], message: { key: "assistant.status.unsupported_version", text: "Version not supported.", unverified: false, admin_hint: null } }) },
  {
    key: "assistant.status.model_missing",
    snapshot: snapshotFor({
      can_generate: false,
      reasons: ["llm_model_missing"],
      message: { key: "assistant.status.model_missing", text: "Model not installed.", unverified: false, admin_hint: "ollama pull qwen2.5:7b-instruct-q4_K_M" },
    }),
  },
  { key: "assistant.status.digest_mismatch", snapshot: snapshotFor({ can_generate: false, reasons: ["llm_digest_mismatch"], message: { key: "assistant.status.digest_mismatch", text: "Build mismatch.", unverified: false, admin_hint: null } }) },
  {
    key: "assistant.status.busy_gpu",
    snapshot: snapshotFor({
      llm: { ...snapshotFor().llm, state: "busy_gpu", busy: { purpose: "batch_features", job_type: null, stage: null, progress_pct: 8 } },
      gpu: { state: "busy_cli", holder: { kind: "cli", purpose: "batch_features", job_type: null, stage: null, progress_done: 12, progress_total: 150 } },
      message: { key: "assistant.status.busy_gpu", text: "Queued.", unverified: false, admin_hint: null },
    }),
  },
  { key: "assistant.status.ready_cold", snapshot: snapshotFor({ llm: { ...snapshotFor().llm, state: "ready_cold", loaded: false }, message: { key: "assistant.status.ready_cold", text: "Ready, cold.", unverified: false, admin_hint: null } }) },
  { key: "assistant.status.ready_warm", snapshot: snapshotFor() },
  { key: "assistant.status.index_missing", snapshot: snapshotFor({ can_generate: false, reasons: ["index_unavailable"], message: { key: "assistant.status.index_missing", text: "No index.", unverified: false, admin_hint: null } }) },
  { key: "assistant.status.index_incompatible", snapshot: snapshotFor({ can_generate: false, reasons: ["index_incompatible"], message: { key: "assistant.status.index_incompatible", text: "Index incompatible.", unverified: false, admin_hint: null } }) },
  { key: "assistant.status.assistant_disabled", snapshot: snapshotFor({ enabled: false, can_generate: false, reasons: ["assistant_disabled"], message: { key: "assistant.status.assistant_disabled", text: "Disabled.", unverified: false, admin_hint: null } }) },
];

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.localStorage.clear();
});

describe("AssistantStatusPanel", () => {
  it("new EN chrome carries no forbidden severity/stage/prognosis wording", () => {
    for (const key of ["assistant.loading", "assistant.load_error", "assistant.admin_details"] as const) {
      expect(findForbidden(en[key], "en")).toEqual([]);
    }
  });

  it("renders a passed status without polling (D-05e)", async () => {
    const passed = snapshotFor({
      message: { key: "assistant.status.ready_warm", text: "Passed in.", unverified: false, admin_hint: null },
    });
    const fetchMock = vi.fn(() => Promise.reject(new Error("poll must not run")));
    vi.stubGlobal("fetch", fetchMock);
    render(<AssistantStatusPanel status={passed} />);
    expect(await screen.findByTestId("assistant-status-message")).toBeDefined();
    expect(screen.getByTestId("assistant-status-message").textContent).toContain("Passed in.");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each(CASES.map((entry) => [entry.key, entry.snapshot] as const))(
    "renders %s verbatim with lang and data-unverified",
    async (_key, snapshot) => {
      stubSnapshot(snapshot);
      render(<AssistantStatusPanel />);
      const message = await screen.findByTestId("assistant-status-message");
      expect(message.textContent).toContain(snapshot.message.text);
      expect(message.getAttribute("lang")).toBe("en");
      expect(message.getAttribute("data-unverified")).toBe("false");
    },
  );

  it("marks VI text unverified with the lang attribute", async () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    stubSnapshot(
      snapshotFor({
        lang: "vi",
        message: { key: "assistant.status.ready_warm", text: "Sẵn sàng.", unverified: true, admin_hint: null },
      }),
    );
    render(
      <I18nProvider>
        <AssistantStatusPanel />
      </I18nProvider>,
    );
    const message = await screen.findByTestId("assistant-status-message");
    expect(message.getAttribute("lang")).toBe("vi");
    expect(message.getAttribute("data-unverified")).toBe("true");
    expect(await screen.findByTestId("unverified-marker")).toBeDefined();
  });

  it("shows the admin hint only for model-missing, inside details", async () => {
    const missing = CASES.find((entry) => entry.key === "assistant.status.model_missing")!.snapshot;
    stubSnapshot(missing);
    const { unmount } = render(<AssistantStatusPanel />);
    await screen.findByTestId("assistant-status-admin");
    expect(screen.getByTestId("assistant-status-admin").textContent).toContain(
      "ollama pull qwen2.5:7b-instruct-q4_K_M",
    );
    unmount();

    const ready = CASES.find((entry) => entry.key === "assistant.status.ready_warm")!.snapshot;
    stubSnapshot(ready);
    render(<AssistantStatusPanel />);
    await screen.findByTestId("assistant-status-message");
    expect(screen.queryByTestId("assistant-status-admin")).toBeNull();
  });

  it("renders no host, port, path or pid in any state", async () => {
    for (const entry of CASES) {
      stubSnapshot(entry.snapshot);
      const { unmount } = render(<AssistantStatusPanel />);
      const root = await screen.findByTestId("assistant-status");
      expect(root.textContent).not.toMatch(/127\.|11434|\/tmp|\bpid\b/i);
      unmount();
      cleanup();
    }
  });

  it("stops polling while the tab is hidden", async () => {
    vi.useFakeTimers();
    stubSnapshot(snapshotFor());
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    render(<AssistantStatusPanel />);
    await vi.advanceTimersByTimeAsync(0);
    expect(vi.mocked(fetch).mock.calls.length).toBe(1);
    await vi.advanceTimersByTimeAsync(10000);
    expect(vi.mocked(fetch).mock.calls.length).toBe(3);
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    await vi.advanceTimersByTimeAsync(30000);
    expect(vi.mocked(fetch).mock.calls.length).toBe(3);
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
  });

  it("shows the spinner plus loading copy in a status role", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    render(<AssistantStatusPanel />);
    const loading = screen.getByRole("status");
    expect(loading.textContent).toContain("Loading assistant status");
  });

  it("shows the load-error copy in an alert box on fetch failure", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("down"))));
    render(<AssistantStatusPanel />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("could not be loaded");
  });

  it("renders backend 503 states as message text, never as fetch failure", async () => {
    const degraded = CASES.find((entry) => entry.key === "assistant.status.server_unreachable")!.snapshot;
    stubSnapshot(degraded);
    render(<AssistantStatusPanel />);
    await screen.findByTestId("assistant-status-message");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByTestId("assistant-status-message").textContent).toContain("Service not running.");
  });

  it("shows the caution bar exactly when can_generate is false", async () => {
    const blocked = CASES.find((entry) => entry.key === "assistant.status.index_missing")!.snapshot;
    stubSnapshot(blocked);
    const { unmount } = render(<AssistantStatusPanel />);
    const message = await screen.findByTestId("assistant-status-message");
    expect(message.className).toContain("assistant-status__message--caution");
    unmount();

    stubSnapshot(snapshotFor());
    render(<AssistantStatusPanel />);
    const ready = await screen.findByTestId("assistant-status-message");
    expect(ready.className).not.toContain("assistant-status__message--caution");
  });

  it("renders null holder progress as the bare purpose", async () => {
    stubSnapshot(
      snapshotFor({
        llm: { ...snapshotFor().llm, state: "busy_gpu", busy: { purpose: "inference", job_type: "inference", stage: null, progress_pct: null } },
        gpu: { state: "busy_torch_job", holder: { kind: "job", purpose: "inference", job_type: "inference", stage: null, progress_done: null, progress_total: null } },
        message: { key: "assistant.status.busy_gpu", text: "Queued.", unverified: false, admin_hint: null },
      }),
    );
    render(<AssistantStatusPanel />);
    await screen.findByTestId("assistant-status-message");
    const busy = screen.getByRole("status");
    expect(busy.textContent).toBe("inference");
  });
});
