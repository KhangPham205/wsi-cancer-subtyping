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

// ---- Phase 15: answer/1.0 contract (D-03) ----------------------------------
// Field-for-field mirror of `wsi_ai.generation.answer_contract.AnswerContract`
// (13 D-47). Unknown fields never appear here: `parseAnswer` builds these
// objects as a whitelist copy and drops everything else.

export type AnswerKind = "insight" | "followup";
export type AnswerOutcome = "generated" | "repaired" | "fallback" | "refused";
export type BlockType = "paragraph" | "bullets" | "callout";
export type BlockVariant = "emergency" | "safety" | "synthetic" | "info";

export interface AnswerSegmentText {
  text: string;
}

export interface AnswerSegmentCite {
  cite: number[];
}

export interface AnswerSegmentCiteModel {
  cite_model: true;
}

export type AnswerSegment = AnswerSegmentText | AnswerSegmentCite | AnswerSegmentCiteModel;

export interface AnswerBlock {
  block_id: string;
  type: BlockType;
  role: string;
  owner: "code" | "llm";
  variant: BlockVariant | null;
  title: string | null;
  segments: AnswerSegment[] | null;
  items: AnswerSegment[][] | null;
}

export interface EvidenceLicence {
  id: string;
  label: string;
  url: string | null;
}

export interface EvidenceAttribution {
  citation: string | null;
  credit_line: string;
  translation_notice: string | null;
  no_endorsement: string | null;
  as_at: string | null;
}

export interface RetrievalInfo {
  rank: number;
  score: number;
  method: string;
  facet_id: string | null;
}

export interface EvidenceItem {
  n: number;
  cite_key: string;
  cited: boolean;
  chunk_id: string;
  doc_id: string | null;
  source_id: string;
  source_version: string | null;
  title: string;
  publisher: string;
  year: number | null;
  section: string | null;
  guideline_context: string | null;
  url: string | null;
  language: string | null;
  snippet: string | null;
  snippet_withheld: "grounding_only" | null;
  retrieved_at: string | null;
  licence: EvidenceLicence;
  display_allowed: boolean;
  display_translation: boolean;
  attribution: EvidenceAttribution;
  retrieval: RetrievalInfo;
  kg_path: string[];
  fixture: boolean;
}

export interface RuleApplied {
  rule_id: string;
  action: "removed" | "replaced" | "appended";
  section: string;
  message_key: string;
}

export interface SafetyRoute {
  category?: string | null;
  secondary?: string | null;
  terminal?: boolean | null;
  urgent_first?: boolean | null;
  [extra: string]: unknown;
}

export interface SafetyBlock {
  filter_version: string;
  router_version: string | null;
  route: SafetyRoute | null;
  rules_applied: RuleApplied[];
  fallback_reason: string | null;
  attempts: number;
  repairs: number;
  input_flags: string[];
}

export interface GroundingCounts {
  sentences_total: number;
  sentences_cited: number;
  sentences_dropped: number;
  citation_validation: string;
  numbers_checked: number;
  numbers_grounded: number;
  glossary_terms_checked: number;
  glossary_terms_grounded: number;
}

export interface QuestionEcho {
  text: string;
  category: string;
  redactions: number;
  truncated: boolean;
}

export interface AnswerProvenance {
  generation_request_id: string | null;
  inference_id: string | null;
  model_provenance: string | null;
  honesty_level: string | null;
  llm_provider: string | null;
  llm_model: string | null;
  llm_model_digest: string | null;
  ollama_version: string | null;
  prompt_template: string | null;
  prompt_templates: Record<string, string>;
  prompt_set_version: string | null;
  schema_sha256: string | null;
  grounded_input_sha256: string | null;
  embedding_model: string | null;
  index_version: string | null;
  kg_version: string | null;
  qf_version: string | null;
  retriever_version: string | null;
  retrieval_signature: string | null;
  ruleset_version: string | null;
  router_version: string | null;
  glossary_version: string | null;
  texts_version: string | null;
  generation_version: string | null;
  generated_at: string | null;
  latency_ms: number | null;
  latency_breakdown_ms: Record<string, number>;
  tokens_out: number | null;
}

export interface Answer {
  schema_version: "answer/1.0";
  answer_id: string;
  kind: AnswerKind;
  language: "en" | "vi";
  language_review: "unverified" | "reviewed" | null;
  outcome: AnswerOutcome;
  outcome_detail: string;
  synthetic: boolean;
  question: QuestionEcho | null;
  blocks: AnswerBlock[];
  evidence: EvidenceItem[];
  safety: SafetyBlock;
  grounding: GroundingCounts;
  provenance: AnswerProvenance;
}

// ---- Phase 15: Phase 14 record shapes (D-04) --------------------------------
// Mirrors of `src/backend/app/schemas/assistant.py` (verified against the
// 14-02 SUMMARY at 15-01 Task 0). Extended here, never rewritten.

export type InsightStatus = "queued" | "running" | "completed" | "failed";

export interface InsightResponse {
  insight_id: string;
  inference_id: string;
  slide_id: string;
  language: "en" | "vi";
  status: InsightStatus;
  stage: string | null;
  tokens_out: number | null;
  job: unknown;
  outcome: AnswerOutcome | null;
  answer: Answer | null;
  error_code: string | null;
  error_message: string | null;
  synthetic: boolean;
  honesty_level: string | null;
  index_id: string | null;
  is_current: boolean;
  stale: boolean;
  created_at: string | null;
  finished_at: string | null;
}

export interface QATurnResponse {
  qa_id: string;
  conversation_id: string;
  inference_id: string;
  turn_index: number;
  language: "en" | "vi";
  question: string;
  suggested_key: string | null;
  router_category: string | null;
  urgent_notice: string | null;
  status: InsightStatus;
  stage: string | null;
  tokens_out: number | null;
  job: unknown;
  outcome: AnswerOutcome | null;
  answer: Answer | null;
  error_code: string | null;
  error_message: string | null;
  synthetic: boolean;
  honesty_level: string | null;
  created_at: string | null;
  finished_at: string | null;
}

export interface ConversationLimits {
  question_max_chars: number;
  max_turns: number;
}

export interface ConversationResponse {
  conversation_id: string | null;
  inference_id: string;
  language: "en" | "vi";
  stale: boolean;
  turns: QATurnResponse[];
  limits: ConversationLimits;
}

export interface EvidenceChunkResponse {
  index_id: string;
  chunk_id: string;
  doc_id: string | null;
  source_id: string;
  source_version: string | null;
  title: string | null;
  publisher: string | null;
  year: number | null;
  section: string | null;
  guideline_context: string | null;
  url: string | null;
  language: string | null;
  snippet: string | null;
  snippet_withheld: string | null;
  retrieved_at: string | null;
  source_status: string | null;
  fixture: boolean;
}

export interface SuggestedQuestion {
  key: string;
  text: string;
  unverified: boolean;
}

/** One report row for the history plus the create/get poll cycle (Phase 15, D-56/D-57). */
export interface ReportJobView {
  job_id: string;
  status: string;
  stage: string | null;
}

export interface ReportInfo {
  report_id: string;
  inference_id: string;
  slide_id: string;
  language: "en" | "vi";
  status: "queued" | "running" | "completed" | "failed";
  stage: string | null;
  job: ReportJobView | null;
  pages: number | null;
  pdf_bytes: number | null;
  pdf_sha256: string | null;
  content_sha256: string;
  synthetic: boolean;
  honesty_level: string | null;
  insight_included: boolean;
  qa_count: number;
  created_at: string | null;
  finished_at: string | null;
  error: { code: string; message: string } | null;
  download_url: string | null;
}

export interface ReportCreateRequest {
  language: "en" | "vi";
  insight_id?: string | null;
  qa_ids?: string[] | null;
}
