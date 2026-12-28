import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
import type { ScreeningResponse } from "../../services/api";
import { ReportPanel, type ReportPanelProps } from "./ReportPanel";
import type { AssistantStatus, ConversationResponse, QATurnResponse, ReportInfo } from "./types";

/**
 * ReportPanel tests (Phase 15, D-60): disabled reasons, queued-to-ready
 * download, D-53 stage labels, history, two-step delete, error display,
 * language default, qa checkboxes default-all, and the XR-07 pipeline-stale
 * path (create disabled, history still downloadable). Fetch is stubbed per
 * route; fake timers drive the 1 s poll.
 */

const INF = "inf_0123456789abcdef";
const CONV = "conv_1111111111111111";
const REP = "rep_aaaaaaaaaaaaaaaa";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.localStorage.clear();
});

function screening(over: Record<string, unknown> = {}): ScreeningResponse {
  return {
    schema_version: "screening/1",
    inference_id: INF,
    slide_id: "slide_test",
    model_id: "model_test",
    language: "en",
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    prediction: {
      predicted_class: "LUAD",
      class_names: ["LUAD", "LUSC"],
      class_display_names: { LUAD: "LUAD", LUSC: "LUSC" },
      class_display_unverified: false,
      confidence: { LUAD: 0.874, LUSC: 0.126 },
      predicted_confidence: 0.874,
      confidence_kind: "uncalibrated",
      raw_probabilities: null,
      calibration: null,
      band: null,
    },
    scope_text: "scope",
    scope_source: "safety_texts",
    texts_version: "safety_texts.v1",
    texts_sha256: "abc",
    model_card: { available: false, reason: null, summary: null },
    heatmap: { available: false, reason: null },
    pipeline_version: "1.1.0",
    disclaimer: "Not for diagnostic use.",
    ...over,
  } as ScreeningResponse;
}

function status(over: Partial<AssistantStatus> = {}): AssistantStatus {
  return {
    schema_version: "assistant-status/1",
    enabled: true,
    checked_at: null,
    cache_ttl_s: 5,
    lang: "en",
    llm: {
      provider: "ollama",
      model: "qwen",
      state: "ready_warm",
      digest_pinned: null,
      digest_installed: null,
      server_version: null,
      loaded: true,
      size_vram: null,
      other_models_loaded: 0,
      busy: null,
    },
    embedder: { model: "bge-m3", state: "ready" },
    index: {
      state: "ready",
      reason_code: null,
      index_id: "idx_0123456789abcdef",
      kg_version: null,
      chunk_count: 270,
      doc_count: 21,
      evidence_languages: ["en"],
      built_at: null,
    },
    gpu: { state: "idle", holder: null },
    queue: { gpu: { running: 0, queued: 0 }, cpu: { running: 0, queued: 0 } },
    languages: ["en", "vi"],
    ruleset_version: "rules_v1",
    versions: {
      router: "router_v1",
      prompts: "prompts_v1",
      glossary: "glossary_v1",
      texts: "safety_texts.v1",
      generation: "generation_v1",
      inference_pipeline: "1.1.0",
    },
    test_mode: { fake_provider: false, fixture_retriever: false, synthetic_models_allowed: false },
    can_generate: true,
    reasons: [],
    message: { key: "assistant.status.ready_warm", text: "Ready.", unverified: false, admin_hint: null },
    ...over,
  } as AssistantStatus;
}

function turnRow(index: number, qaId: string): QATurnResponse {
  return {
    qa_id: qaId,
    conversation_id: CONV,
    inference_id: INF,
    turn_index: index,
    language: "en",
    question: `Question ${index}?`,
    suggested_key: null,
    router_category: null,
    urgent_notice: null,
    status: "completed",
    stage: null,
    tokens_out: null,
    job: null,
    outcome: "generated",
    answer: null,
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
  } as unknown as QATurnResponse;
}

function reportRow(over: Partial<ReportInfo> = {}): ReportInfo {
  return {
    report_id: REP,
    inference_id: INF,
    slide_id: "slide_test",
    language: "en",
    status: "queued",
    stage: "rendering_pdf",
    job: null,
    pages: null,
    pdf_bytes: null,
    pdf_sha256: null,
    content_sha256: "0".repeat(64),
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    insight_included: false,
    qa_count: 0,
    created_at: "2026-10-22T00:00:00Z",
    finished_at: null,
    error: null,
    download_url: null,
    ...over,
  };
}

function json(body: unknown, responseStatus = 200) {
  return new Response(JSON.stringify(body), {
    status: responseStatus,
    headers: { "Content-Type": "application/json" },
  });
}

function errorBody(code: string, responseStatus: number) {
  return json({ error: { code, detail: `${code} detail` } }, responseStatus);
}

interface ReportPlan {
  conversation?: (lang: string) => Response;
  create?: (body: Record<string, unknown>) => Response;
  report?: (reportId: string) => Response;
  history?: () => Response;
  remove?: (reportId: string) => Response;
}

function stubReport(plan: ReportPlan) {
  const calls: { method: string; href: string; body?: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown, init?: { method?: string; body?: string }) => {
      const href = String(url);
      const method = init?.method ?? "GET";
      let body: unknown;
      try {
        body = init?.body !== undefined ? (JSON.parse(init.body) as unknown) : undefined;
      } catch {
        body = undefined;
      }
      calls.push({ method, href, body });
      if (method === "POST" && href.includes(`/api/inference/${INF}/reports`)) {
        if (!plan.create) return Promise.reject(new Error(`unexpected report POST ${href}`));
        return Promise.resolve(plan.create((body ?? {}) as Record<string, unknown>));
      }
      if (method === "GET" && href.includes("/api/reports/") && !href.includes(`/api/inference/${INF}/reports`)) {
        if (!plan.report) return Promise.reject(new Error(`unexpected report GET ${href}`));
        return Promise.resolve(plan.report(href.split("/api/reports/")[1].split("?")[0]));
      }
      if (method === "GET" && href.includes(`/api/inference/${INF}/reports`)) {
        if (!plan.history) return Promise.reject(new Error(`unexpected history GET ${href}`));
        return Promise.resolve(plan.history());
      }
      if (method === "DELETE" && href.includes("/api/reports/")) {
        if (!plan.remove) return Promise.reject(new Error(`unexpected DELETE ${href}`));
        return Promise.resolve(plan.remove(href.split("/api/reports/")[1].split("?")[0]));
      }
      if (method === "GET" && href.includes(`/api/inference/${INF}/conversation`)) {
        if (!plan.conversation) return Promise.reject(new Error(`unexpected conversation GET ${href}`));
        const lang = new URL(href, "http://localhost").searchParams.get("language") ?? "en";
        return Promise.resolve(plan.conversation(lang));
      }
      return Promise.reject(new Error(`unexpected fetch ${method} ${href}`));
    }),
  );
  return calls;
}

function conversationWith(turns: QATurnResponse[]): ConversationResponse {
  return {
    conversation_id: CONV,
    inference_id: INF,
    language: "en",
    stale: false,
    turns,
    limits: { question_max_chars: 500, max_turns: 30 },
  };
}

function props(over: Partial<ReportPanelProps> = {}): ReportPanelProps {
  return {
    inferenceId: INF,
    screening: screening(),
    modelAvailable: true,
    status: status(),
    statusError: false,
    pipelineStale: false,
    inferenceStale: false,
    onPipelineConflict: () => {},
    onStaleConflict: () => {},
    ...over,
  };
}

function setupPanel(plan: ReportPlan, over: Partial<ReportPanelProps> = {}) {
  const calls = stubReport(plan);
  render(
    <I18nProvider>
      <ReportPanel {...props(over)} />
    </I18nProvider>,
  );
  return calls;
}

describe("ReportPanel", () => {
  it("disables creation with the reason line when no model is available", async () => {
    setupPanel(
      {
        conversation: () => json(conversationWith([])),
        history: () => json([]),
      },
      { modelAvailable: false },
    );
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeTruthy();
    expect((screen.getByTestId("report-create") as HTMLButtonElement).disabled).toBe(true);
  });

  it("checks every qa box by default and posts null qa_ids when all stay on", async () => {
    const turns = [turnRow(0, "qa_aaaaaaaaaaaaaaaa"), turnRow(1, "qa_bbbbbbbbbbbbbbbb")];
    const calls = setupPanel({
      conversation: () => json(conversationWith(turns)),
      history: () => json([]),
      create: () => json(reportRow({ status: "queued" })),
      report: () => json(reportRow({ status: "queued" })),
    });
    const first = (await screen.findByTestId("report-qa-qa_aaaaaaaaaaaaaaaa")) as HTMLInputElement;
    const second = (await screen.findByTestId("report-qa-qa_bbbbbbbbbbbbbbbb")) as HTMLInputElement;
    expect(first.checked).toBe(true);
    expect(second.checked).toBe(true);
    fireEvent.click(screen.getByTestId("report-create"));
    await screen.findByTestId("report-stage");
    const post = calls.find((call) => call.method === "POST");
    expect(post?.body).toMatchObject({ language: "en", qa_ids: null });
  });

  it("posts explicit qa_ids when a turn is unticked", async () => {
    const turns = [turnRow(0, "qa_aaaaaaaaaaaaaaaa"), turnRow(1, "qa_bbbbbbbbbbbbbbbb")];
    const calls = setupPanel({
      conversation: () => json(conversationWith(turns)),
      history: () => json([]),
      create: () => json(reportRow({ status: "queued" })),
      report: () => json(reportRow({ status: "queued" })),
    });
    await screen.findByTestId("report-qa-qa_aaaaaaaaaaaaaaaa");
    fireEvent.click(screen.getByTestId("report-qa-qa_bbbbbbbbbbbbbbbb"));
    fireEvent.click(screen.getByTestId("report-create"));
    await screen.findByTestId("report-stage");
    const post = calls.find((call) => call.method === "POST");
    expect(post?.body).toMatchObject({ qa_ids: ["qa_aaaaaaaaaaaaaaaa"] });
  });

  it("polls from queued to ready and shows the download link with stage labels", async () => {
    setupPanel({
      conversation: () => json(conversationWith([])),
      history: () => json([]),
      create: () => json(reportRow({ status: "queued", stage: "rendering_images" })),
      report: () =>
        json(
          reportRow({
            status: "completed",
            pages: 4,
            pdf_bytes: 22014,
            download_url: `/api/reports/${REP}/pdf`,
          }),
        ),
    });
    fireEvent.click(screen.getByTestId("report-create"));
    expect(await screen.findByTestId("report-stage")).toHaveTextContent("Rendering images");
    const download = (await screen.findByTestId("report-download", undefined, {
      timeout: 10000,
    })) as HTMLAnchorElement;
    expect(download.getAttribute("href")).toBe(`/api/reports/${REP}/pdf`);
    expect(download.hasAttribute("download")).toBe(true);
  });

  it("shows history rows with a two-step delete", async () => {
    const calls = setupPanel({
      conversation: () => json(conversationWith([])),
      history: () =>
        json([
          reportRow({
            status: "completed",
            pages: 4,
            pdf_bytes: 22014,
            download_url: `/api/reports/${REP}/pdf`,
          }),
        ]),
      report: () => json(reportRow({ status: "completed", download_url: `/api/reports/${REP}/pdf` })),
      remove: () => new Response(null, { status: 204 }),
    });
    expect(await screen.findByTestId(`report-history-${REP}`)).toBeTruthy();
    expect(screen.getByTestId(`report-download-${REP}`)).toBeTruthy();
    fireEvent.click(screen.getByTestId(`report-delete-${REP}`));
    expect(screen.getByTestId(`report-delete-confirm-${REP}`)).toBeTruthy();
    fireEvent.click(screen.getByTestId(`report-delete-confirm-${REP}`));
    await act(async () => {});
    expect(calls.some((call) => call.method === "DELETE")).toBe(true);
  });

  it("shows the error line on a failed create", async () => {
    setupPanel({
      conversation: () => json(conversationWith([])),
      history: () => json([]),
      create: () => errorBody("report_not_ready", 409),
    });
    fireEvent.click(screen.getByTestId("report-create"));
    const error = await screen.findByTestId("report-error");
    expect(error.textContent).toContain("report_not_ready");
  });

  it("disables creation on pipeline-stale but keeps history downloadable", async () => {
    const pipelineConflict = vi.fn();
    setupPanel(
      {
        conversation: () => json(conversationWith([])),
        history: () =>
          json([
            reportRow({
              status: "completed",
              pages: 4,
              pdf_bytes: 22014,
              download_url: `/api/reports/${REP}/pdf`,
            }),
          ]),
        report: () => json(reportRow({ status: "completed", download_url: `/api/reports/${REP}/pdf` })),
        create: () => errorBody("inference_pipeline_stale", 409),
      },
      { pipelineStale: true, onPipelineConflict: pipelineConflict },
    );
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeTruthy();
    expect((screen.getByTestId("report-create") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId(`report-download-${REP}`)).toBeTruthy();
  });

  it("defaults the language select to the UI language", async () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    setupPanel({
      conversation: () => json(conversationWith([])),
      history: () => json([]),
    });
    const select = (await screen.findByTestId("report-language")) as HTMLSelectElement;
    expect(select.value).toBe("vi");
  });

  it("reads the questions again when its section is reopened, keeping what the user unticked", async () => {
    const first = "qa_00000000000000a1";
    const second = "qa_00000000000000a2";
    let turns = [turnRow(1, first)];
    stubReport({ conversation: () => json(conversationWith(turns)), history: () => json([]) });
    const panel = (visible: boolean) => (
      <I18nProvider>
        <ReportPanel {...props()} visible={visible} />
      </I18nProvider>
    );
    const { rerender } = render(panel(true));
    fireEvent.click(await screen.findByTestId(`report-qa-${first}`));
    expect(screen.getByTestId(`report-qa-${first}`)).not.toBeChecked();

    turns = [turnRow(1, first), turnRow(2, second)]; // asked in the Assistant section meanwhile
    rerender(panel(false));
    rerender(panel(true));
    expect(await screen.findByTestId(`report-qa-${second}`)).toBeChecked();
    expect(screen.getByTestId(`report-qa-${first}`)).not.toBeChecked();
  });
});
