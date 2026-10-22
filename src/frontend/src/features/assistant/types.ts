/**
 * Assistant status types (Phase 14, D-39): a one-to-one mirror of the backend
 * `assistant-status/1` contract field names. No generation-answer types live
 * here — Phase 15 extends this seam file (15 D-01).
 */

export interface AssistantLlmBusy {
  purpose: string | null;
  job_type: string | null;
  stage: string | null;
  progress_pct: number | null;
}

export interface AssistantLlmState {
  provider: string;
  model: string;
  state: string;
  digest_pinned: string | null;
  digest_installed: string | null;
  server_version: string | null;
  loaded: boolean;
  size_vram: number | null;
  other_models_loaded: number;
  busy: AssistantLlmBusy | null;
}

export interface AssistantEmbedderState {
  model: string;
  state: string;
}

export interface AssistantIndexState {
  state: string;
  reason_code: string | null;
  index_id: string | null;
  kg_version: string | null;
  chunk_count: number | null;
  doc_count: number | null;
  evidence_languages: string[];
  built_at: string | null;
}

export interface AssistantGpuHolder {
  kind: string | null;
  purpose: string | null;
  job_type: string | null;
  stage: string | null;
  progress_done: number | null;
  progress_total: number | null;
}

export interface AssistantGpuState {
  state: string;
  holder: AssistantGpuHolder | null;
}

export interface AssistantLaneQueue {
  running: number;
  queued: number;
}

export interface AssistantQueueState {
  gpu: AssistantLaneQueue;
  cpu: AssistantLaneQueue;
}

export interface AssistantVersions {
  router: string | null;
  prompts: string | null;
  glossary: string | null;
  texts: string | null;
  generation: string | null;
  inference_pipeline: string | null;
}

export interface AssistantTestMode {
  fake_provider: boolean;
  fixture_retriever: boolean;
  synthetic_models_allowed: boolean;
}

export interface AssistantStatusMessage {
  key: string;
  text: string;
  unverified: boolean;
  admin_hint: string | null;
}

export interface AssistantStatus {
  schema_version: "assistant-status/1";
  enabled: boolean;
  checked_at: string | null;
  cache_ttl_s: number;
  lang: "en" | "vi";
  llm: AssistantLlmState;
  embedder: AssistantEmbedderState;
  index: AssistantIndexState;
  gpu: AssistantGpuState;
  queue: AssistantQueueState;
  languages: string[];
  ruleset_version: string | null;
  versions: AssistantVersions;
  test_mode: AssistantTestMode;
  can_generate: boolean;
  reasons: string[];
  message: AssistantStatusMessage;
}
