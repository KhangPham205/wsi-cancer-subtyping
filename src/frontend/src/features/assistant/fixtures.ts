import type { AssistantStatus } from "./types";

/** Minimal valid `assistant-status/1` snapshot; tests override per state. */
export function snapshotFor(overrides: Partial<AssistantStatus> = {}): AssistantStatus {
  return {
    schema_version: "assistant-status/1",
    enabled: true,
    checked_at: "2026-10-22T00:00:00Z",
    cache_ttl_s: 5,
    lang: "en",
    llm: {
      provider: "ollama",
      model: "qwen2.5:7b-instruct-q4_K_M",
      state: "ready_warm",
      digest_pinned: "845dbda0…697e",
      digest_installed: "845dbda0…697e",
      server_version: "0.40.6",
      loaded: true,
      size_vram: null,
      other_models_loaded: 0,
      busy: null,
    },
    embedder: { model: "bge-m3:567m", state: "ready" },
    index: {
      state: "ready",
      reason_code: null,
      index_id: "idx_8cf237528cb333ff",
      kg_version: "kg_v1",
      chunk_count: 270,
      doc_count: 21,
      evidence_languages: ["en"],
      built_at: "2026-10-20T06:03:13Z",
    },
    gpu: { state: "free", holder: null },
    queue: {
      gpu: { running: 0, queued: 0 },
      cpu: { running: 0, queued: 0 },
    },
    languages: ["en", "vi"],
    ruleset_version: "rules_v1",
    versions: {
      router: "router-1.0.0",
      prompts: "prompts-1.0.0",
      glossary: "gloss_v1",
      texts: "safety_texts.v1",
      generation: "gen-1.0.0",
      inference_pipeline: "1.1.0",
    },
    test_mode: { fake_provider: false, fixture_retriever: false, synthetic_models_allowed: false },
    can_generate: true,
    reasons: [],
    message: { key: "assistant.status.ready_warm", text: "Ready.", unverified: false, admin_hint: null },
    ...overrides,
  };
}
