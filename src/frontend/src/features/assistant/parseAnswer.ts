import { ApiError } from "../../services/api";
import type {
  Answer,
  AnswerBlock,
  AnswerOutcome,
  AnswerProvenance,
  AnswerSegment,
  BlockType,
  BlockVariant,
  EvidenceAttribution,
  EvidenceItem,
  EvidenceLicence,
  GroundingCounts,
  QuestionEcho,
  RetrievalInfo,
  RuleApplied,
  SafetyBlock,
} from "./types";

/**
 * Whitelist answer parsing over `answer/1.0` (Phase 15, D-03).
 *
 * Every answer the API serves passes through `parseAnswer` before a
 * component may read it. Unknown fields (notably `raw_output_text` and
 * `matched_excerpt`) are dropped; a non-`https:` `url` or `licence.url`
 * becomes `null`; an unknown segment kind, block type or variant throws
 * `ApiError("…", "invalid_answer", 0)`.
 */

// Mirror of `OUTCOME_DETAILS` in `wsi_ai.generation.answer_contract` (13 D-48).
const OUTCOME_DETAILS: Record<AnswerOutcome, readonly string[]> = {
  generated: ["clean", "unanswerable"],
  repaired: ["auto_fixed", "repaired", "redacted"],
  fallback: ["validation_failed", "insufficient_evidence", "evidence_all_dropped", "render_invariant_failed"],
  refused: ["router_template", "urgent_template", "crisis_template"],
};

const BLOCK_TYPES: readonly string[] = ["paragraph", "bullets", "callout"];
const BLOCK_VARIANTS: readonly string[] = ["emergency", "safety", "synthetic", "info"];
const ANSWER_ID_RE = /^(ins|ans)_[0-9a-f]{16}$/;
const CITE_KEY_RE = /^E[1-8]$/;

/**
 * Whitelist of every `answer/1.0` property, keyed by schema definition name.
 * `contractKeys.test.ts` pins this against Phase 13's
 * `answer_contract.schema.json`: any schema property without an entry here
 * fails CI, so contract drift is caught before it reaches a component.
 */
export const CONTRACT_KEYS: Record<string, readonly string[]> = {
  AnswerContract: [
    "schema_version",
    "answer_id",
    "kind",
    "language",
    "language_review",
    "outcome",
    "outcome_detail",
    "synthetic",
    "question",
    "blocks",
    "evidence",
    "safety",
    "grounding",
    "provenance",
  ],
  Block: ["block_id", "type", "role", "owner", "variant", "title", "segments", "items"],
  Segment: ["text", "cite", "cite_model"],
  ContractEvidenceItem: [
    "n",
    "cite_key",
    "cited",
    "chunk_id",
    "doc_id",
    "source_id",
    "source_version",
    "title",
    "publisher",
    "year",
    "section",
    "guideline_context",
    "url",
    "language",
    "snippet",
    "snippet_withheld",
    "retrieved_at",
    "licence",
    "display_allowed",
    "display_translation",
    "attribution",
    "retrieval",
    "kg_path",
    "fixture",
  ],
  EvidenceAttribution: ["citation", "credit_line", "translation_notice", "no_endorsement", "as_at"],
  EvidenceLicence: ["id", "label", "url"],
  RetrievalInfo: ["rank", "score", "method", "facet_id"],
  RuleApplied: ["rule_id", "action", "section", "message_key"],
  SafetyBlock: [
    "filter_version",
    "router_version",
    "route",
    "rules_applied",
    "fallback_reason",
    "attempts",
    "repairs",
    "input_flags",
  ],
  GroundingCounts: [
    "sentences_total",
    "sentences_cited",
    "sentences_dropped",
    "citation_validation",
    "numbers_checked",
    "numbers_grounded",
    "glossary_terms_checked",
    "glossary_terms_grounded",
  ],
  QuestionEcho: ["text", "category", "redactions", "truncated"],
  Provenance: [
    "generation_request_id",
    "inference_id",
    "model_provenance",
    "honesty_level",
    "llm_provider",
    "llm_model",
    "llm_model_digest",
    "ollama_version",
    "prompt_template",
    "prompt_templates",
    "prompt_set_version",
    "schema_sha256",
    "grounded_input_sha256",
    "embedding_model",
    "index_version",
    "kg_version",
    "qf_version",
    "retriever_version",
    "retrieval_signature",
    "ruleset_version",
    "router_version",
    "glossary_version",
    "texts_version",
    "generation_version",
    "generated_at",
    "latency_ms",
    "latency_breakdown_ms",
    "tokens_out",
  ],
};

function invalidAnswer(detail: string): ApiError {
  return new ApiError(`Invalid answer: ${detail}`, "invalid_answer", 0);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function asNonEmptyString(value: unknown, what: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw invalidAnswer(`${what} must be a non-empty string.`);
  }
  return value;
}

function asNullableString(value: unknown, what: string): string | null {
  if (value === null || value === undefined) {
    return null;
  }
  if (typeof value !== "string") {
    throw invalidAnswer(`${what} must be a string or null.`);
  }
  return value;
}

function asBoolean(value: unknown, what: string): boolean {
  if (typeof value !== "boolean") {
    throw invalidAnswer(`${what} must be a boolean.`);
  }
  return value;
}

function asNumber(value: unknown, what: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw invalidAnswer(`${what} must be a finite number.`);
  }
  return value;
}

function asInt(value: unknown, what: string, minimum: number): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < minimum) {
    throw invalidAnswer(`${what} must be an integer >= ${minimum}.`);
  }
  return value;
}

/** Keep only `https:` URLs; everything else (notably `javascript:`) is `null`. */
function nullHttps(value: unknown): string | null {
  if (typeof value !== "string" || !value.startsWith("https://")) {
    return null;
  }
  return value;
}

function copySegment(raw: unknown): AnswerSegment {
  if (!isRecord(raw)) {
    throw invalidAnswer("unknown segment kind (not an object).");
  }
  const hasText = raw.text !== null && raw.text !== undefined;
  const hasCite = raw.cite !== null && raw.cite !== undefined;
  const hasCiteModel = raw.cite_model !== null && raw.cite_model !== undefined;
  if (Number(hasText) + Number(hasCite) + Number(hasCiteModel) !== 1) {
    throw invalidAnswer("unknown segment kind (expected exactly one of text/cite/cite_model).");
  }
  if (hasText) {
    return { text: asNonEmptyString(raw.text, "segment.text") };
  }
  if (hasCite) {
    if (!Array.isArray(raw.cite) || raw.cite.length === 0) {
      throw invalidAnswer("segment.cite must hold 1-based evidence ordinals.");
    }
    for (const n of raw.cite) {
      if (typeof n !== "number" || !Number.isInteger(n) || n < 1) {
        throw invalidAnswer("segment.cite must hold 1-based evidence ordinals.");
      }
    }
    return { cite: [...(raw.cite as number[])] };
  }
  if (raw.cite_model !== true) {
    throw invalidAnswer("unknown segment kind (cite_model must be true).");
  }
  return { cite_model: true };
}

function copyBlock(raw: unknown, index: number): AnswerBlock {
  if (!isRecord(raw)) {
    throw invalidAnswer(`block ${index} is not an object.`);
  }
  const type = raw.type;
  if (typeof type !== "string" || !BLOCK_TYPES.includes(type)) {
    throw invalidAnswer(`unknown block type ${JSON.stringify(type)}.`);
  }
  const variant = raw.variant ?? null;
  if (variant !== null && (typeof variant !== "string" || !BLOCK_VARIANTS.includes(variant))) {
    throw invalidAnswer(`unknown block variant ${JSON.stringify(variant)}.`);
  }
  const role = asNonEmptyString(raw.role, `block ${index} role`);
  const expectedId = `b${String(index).padStart(2, "0")}-${role}`;
  if (raw.block_id !== expectedId) {
    throw invalidAnswer(`block ${index} id ${JSON.stringify(raw.block_id)} is not stable (expected ${expectedId}).`);
  }
  const owner = raw.owner;
  if (owner !== "code" && owner !== "llm") {
    throw invalidAnswer(`block ${index} owner must be code or llm.`);
  }
  const hasSegments = raw.segments !== null && raw.segments !== undefined;
  const hasItems = raw.items !== null && raw.items !== undefined;
  if (hasSegments === hasItems) {
    throw invalidAnswer(`block ${index} holds exactly one of segments/items.`);
  }
  let segments: AnswerSegment[] | null = null;
  let items: AnswerSegment[][] | null = null;
  if (hasSegments) {
    if (!Array.isArray(raw.segments) || raw.segments.length === 0) {
      throw invalidAnswer(`block ${index} segments must be non-empty.`);
    }
    segments = (raw.segments as unknown[]).map((entry) => copySegment(entry));
  } else {
    if (!Array.isArray(raw.items) || raw.items.length === 0) {
      throw invalidAnswer(`block ${index} items must hold at least one non-empty row.`);
    }
    items = (raw.items as unknown[]).map((row) => {
      if (!Array.isArray(row) || row.length === 0) {
        throw invalidAnswer(`block ${index} items must hold at least one non-empty row.`);
      }
      return (row as unknown[]).map((entry) => copySegment(entry));
    });
  }
  return {
    block_id: expectedId,
    type: type as BlockType,
    role,
    owner,
    variant: variant as BlockVariant | null,
    title: asNullableString(raw.title, `block ${index} title`),
    segments,
    items,
  };
}

function copyLicence(raw: unknown, what: string): EvidenceLicence {
  if (!isRecord(raw)) {
    throw invalidAnswer(`${what} licence is not an object.`);
  }
  return {
    id: asNonEmptyString(raw.id, `${what} licence.id`),
    label: asNonEmptyString(raw.label, `${what} licence.label`),
    url: nullHttps(raw.url),
  };
}

function copyAttribution(raw: unknown, what: string): EvidenceAttribution {
  if (!isRecord(raw)) {
    throw invalidAnswer(`${what} attribution is not an object.`);
  }
  return {
    citation: asNullableString(raw.citation, `${what} attribution.citation`),
    credit_line: asNonEmptyString(raw.credit_line, `${what} attribution.credit_line`),
    translation_notice: asNullableString(raw.translation_notice, `${what} attribution.translation_notice`),
    no_endorsement: asNullableString(raw.no_endorsement, `${what} attribution.no_endorsement`),
    as_at: asNullableString(raw.as_at, `${what} attribution.as_at`),
  };
}

function copyRetrieval(raw: unknown, what: string): RetrievalInfo {
  if (!isRecord(raw)) {
    throw invalidAnswer(`${what} retrieval is not an object.`);
  }
  return {
    rank: asInt(raw.rank, `${what} retrieval.rank`, 0),
    score: asNumber(raw.score, `${what} retrieval.score`),
    method: asNonEmptyString(raw.method, `${what} retrieval.method`),
    facet_id: asNullableString(raw.facet_id, `${what} retrieval.facet_id`),
  };
}

function copyEvidence(raw: unknown, index: number): EvidenceItem {
  if (!isRecord(raw)) {
    throw invalidAnswer(`evidence ${index} is not an object.`);
  }
  const what = `evidence ${index}`;
  const citeKey = asNonEmptyString(raw.cite_key, `${what} cite_key`);
  if (!CITE_KEY_RE.test(citeKey)) {
    throw invalidAnswer(`${what} cite_key ${JSON.stringify(citeKey)} is not E1-E8.`);
  }
  const snippet = raw.snippet ?? null;
  const withheld = raw.snippet_withheld ?? null;
  if (snippet !== null && typeof snippet !== "string") {
    throw invalidAnswer(`${what} snippet must be a string or null.`);
  }
  if ((snippet === null) === (withheld === null)) {
    throw invalidAnswer(`${what} carries a snippet or a withholding reason, never both/neither.`);
  }
  if (withheld !== null && withheld !== "grounding_only") {
    throw invalidAnswer(`${what} snippet_withheld must be grounding_only.`);
  }
  const year = raw.year ?? null;
  if (year !== null && (typeof year !== "number" || !Number.isInteger(year))) {
    throw invalidAnswer(`${what} year must be an integer or null.`);
  }
  const kgPath = raw.kg_path ?? [];
  if (!Array.isArray(kgPath)) {
    throw invalidAnswer(`${what} kg_path must be an array of strings.`);
  }
  for (const entry of kgPath) {
    if (typeof entry !== "string") {
      throw invalidAnswer(`${what} kg_path must be an array of strings.`);
    }
  }
  return {
    n: asInt(raw.n, `${what} n`, 1),
    cite_key: citeKey,
    cited: asBoolean(raw.cited, `${what} cited`),
    chunk_id: asNonEmptyString(raw.chunk_id, `${what} chunk_id`),
    doc_id: asNullableString(raw.doc_id, `${what} doc_id`),
    source_id: asNonEmptyString(raw.source_id, `${what} source_id`),
    source_version: asNullableString(raw.source_version, `${what} source_version`),
    title: asNonEmptyString(raw.title, `${what} title`),
    publisher: asNonEmptyString(raw.publisher, `${what} publisher`),
    year,
    section: asNullableString(raw.section, `${what} section`),
    guideline_context: asNullableString(raw.guideline_context, `${what} guideline_context`),
    url: nullHttps(raw.url),
    language: asNullableString(raw.language, `${what} language`),
    snippet,
    snippet_withheld: withheld,
    retrieved_at: asNullableString(raw.retrieved_at, `${what} retrieved_at`),
    licence: copyLicence(raw.licence, what),
    display_allowed: asBoolean(raw.display_allowed, `${what} display_allowed`),
    display_translation: asBoolean(raw.display_translation, `${what} display_translation`),
    attribution: copyAttribution(raw.attribution, what),
    retrieval: copyRetrieval(raw.retrieval, what),
    kg_path: [...(kgPath as string[])],
    fixture: raw.fixture === undefined ? false : asBoolean(raw.fixture, `${what} fixture`),
  };
}

function copyRule(raw: unknown, index: number): RuleApplied {
  if (!isRecord(raw)) {
    throw invalidAnswer(`safety.rules_applied ${index} is not an object.`);
  }
  const action = raw.action;
  if (action !== "removed" && action !== "replaced" && action !== "appended") {
    throw invalidAnswer(`safety.rules_applied ${index} has an unknown action.`);
  }
  return {
    rule_id: asNonEmptyString(raw.rule_id, `safety.rules_applied ${index} rule_id`),
    action,
    section: asNonEmptyString(raw.section, `safety.rules_applied ${index} section`),
    message_key: asNonEmptyString(raw.message_key, `safety.rules_applied ${index} message_key`),
  };
}

function copySafety(raw: unknown): SafetyBlock {
  if (!isRecord(raw)) {
    throw invalidAnswer("safety is not an object.");
  }
  const rulesRaw = raw.rules_applied ?? [];
  if (!Array.isArray(rulesRaw)) {
    throw invalidAnswer("safety.rules_applied must be an array.");
  }
  const route = raw.route ?? null;
  if (route !== null && !isRecord(route)) {
    throw invalidAnswer("safety.route must be an object or null.");
  }
  const flags = raw.input_flags ?? [];
  if (!Array.isArray(flags)) {
    throw invalidAnswer("safety.input_flags must be an array.");
  }
  for (const flag of flags) {
    if (typeof flag !== "string") {
      throw invalidAnswer("safety.input_flags must be an array of strings.");
    }
  }
  return {
    filter_version: typeof raw.filter_version === "string" ? raw.filter_version : "rules_v1",
    router_version: asNullableString(raw.router_version, "safety.router_version"),
    route: route === null ? null : { ...(route as Record<string, unknown>) },
    rules_applied: (rulesRaw as unknown[]).map((entry, index) => copyRule(entry, index)),
    fallback_reason: asNullableString(raw.fallback_reason, "safety.fallback_reason"),
    attempts: raw.attempts === undefined ? 0 : asInt(raw.attempts, "safety.attempts", 0),
    repairs: raw.repairs === undefined ? 0 : asInt(raw.repairs, "safety.repairs", 0),
    input_flags: [...(flags as string[])],
  };
}

function copyGrounding(raw: unknown): GroundingCounts {
  if (!isRecord(raw)) {
    throw invalidAnswer("grounding is not an object.");
  }
  return {
    sentences_total: asInt(raw.sentences_total, "grounding.sentences_total", 0),
    sentences_cited: asInt(raw.sentences_cited, "grounding.sentences_cited", 0),
    sentences_dropped: asInt(raw.sentences_dropped, "grounding.sentences_dropped", 0),
    citation_validation: asNonEmptyString(raw.citation_validation, "grounding.citation_validation"),
    numbers_checked: asInt(raw.numbers_checked, "grounding.numbers_checked", 0),
    numbers_grounded: asInt(raw.numbers_grounded, "grounding.numbers_grounded", 0),
    glossary_terms_checked: asInt(raw.glossary_terms_checked, "grounding.glossary_terms_checked", 0),
    glossary_terms_grounded: asInt(raw.glossary_terms_grounded, "grounding.glossary_terms_grounded", 0),
  };
}

function copyQuestion(raw: unknown): QuestionEcho | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (!isRecord(raw)) {
    throw invalidAnswer("question is not an object.");
  }
  const text = asNonEmptyString(raw.text, "question.text");
  if (text.length > 500) {
    throw invalidAnswer("question.text is longer than 500 characters.");
  }
  return {
    text,
    category: asNonEmptyString(raw.category, "question.category"),
    redactions: asInt(raw.redactions, "question.redactions", 0),
    truncated: asBoolean(raw.truncated, "question.truncated"),
  };
}

function copyProvenance(raw: unknown): AnswerProvenance {
  if (!isRecord(raw)) {
    if (raw === null || raw === undefined) {
      raw = {};
    } else {
      throw invalidAnswer("provenance is not an object.");
    }
  }
  const src = raw as Record<string, unknown>;
  const str = (key: string): string | null => asNullableString(src[key], `provenance.${key}`);
  const num = (key: string): number | null => {
    const value = src[key];
    if (value === null || value === undefined) {
      return null;
    }
    return asNumber(value, `provenance.${key}`);
  };
  const templates = src.prompt_templates ?? {};
  if (!isRecord(templates)) {
    throw invalidAnswer("provenance.prompt_templates must be an object.");
  }
  for (const [key, value] of Object.entries(templates)) {
    if (typeof value !== "string") {
      throw invalidAnswer(`provenance.prompt_templates ${key} must be a string.`);
    }
  }
  const breakdown = src.latency_breakdown_ms ?? {};
  if (!isRecord(breakdown)) {
    throw invalidAnswer("provenance.latency_breakdown_ms must be an object.");
  }
  const breakdownOut: Record<string, number> = {};
  for (const [key, value] of Object.entries(breakdown)) {
    breakdownOut[key] = asNumber(value, `provenance.latency_breakdown_ms ${key}`);
  }
  const templatesOut: Record<string, string> = {};
  for (const [key, value] of Object.entries(templates)) {
    templatesOut[key] = value as string;
  }
  return {
    generation_request_id: str("generation_request_id"),
    inference_id: str("inference_id"),
    model_provenance: str("model_provenance"),
    honesty_level: str("honesty_level"),
    llm_provider: str("llm_provider"),
    llm_model: str("llm_model"),
    llm_model_digest: str("llm_model_digest"),
    ollama_version: str("ollama_version"),
    prompt_template: str("prompt_template"),
    prompt_templates: templatesOut,
    prompt_set_version: str("prompt_set_version"),
    schema_sha256: str("schema_sha256"),
    grounded_input_sha256: str("grounded_input_sha256"),
    embedding_model: str("embedding_model"),
    index_version: str("index_version"),
    kg_version: str("kg_version"),
    qf_version: str("qf_version"),
    retriever_version: str("retriever_version"),
    retrieval_signature: str("retrieval_signature"),
    ruleset_version: str("ruleset_version"),
    router_version: str("router_version"),
    glossary_version: str("glossary_version"),
    texts_version: str("texts_version"),
    generation_version: str("generation_version"),
    generated_at: str("generated_at"),
    latency_ms: num("latency_ms"),
    latency_breakdown_ms: breakdownOut,
    tokens_out: (() => {
      const value = src.tokens_out;
      if (value === null || value === undefined) {
        return null;
      }
      return asInt(value, "provenance.tokens_out", 0);
    })(),
  };
}

/**
 * Whitelist-copy one `answer/1.0` payload. Unknown fields are dropped, so
 * `raw_output_text` and `matched_excerpt` can never reach a component.
 */
export function parseAnswer(json: unknown): Answer {
  if (!isRecord(json)) {
    throw invalidAnswer("not an object.");
  }
  if (json.schema_version !== "answer/1.0") {
    throw invalidAnswer(`unknown schema ${JSON.stringify(json.schema_version)}.`);
  }
  const answerId = json.answer_id;
  if (typeof answerId !== "string" || !ANSWER_ID_RE.test(answerId)) {
    throw invalidAnswer(`bad answer id ${JSON.stringify(answerId)}.`);
  }
  const kind = json.kind;
  if (kind !== "insight" && kind !== "followup") {
    throw invalidAnswer(`unknown kind ${JSON.stringify(kind)}.`);
  }
  const language = json.language;
  if (language !== "en" && language !== "vi") {
    throw invalidAnswer(`unknown language ${JSON.stringify(language)}.`);
  }
  const review = json.language_review ?? null;
  if (language === "en") {
    if (review !== null) {
      throw invalidAnswer("language_review is null for en.");
    }
  } else if (review !== "unverified" && review !== "reviewed") {
    throw invalidAnswer("language_review carries the VI review status.");
  }
  const outcome = json.outcome;
  if (
    outcome !== "generated" &&
    outcome !== "repaired" &&
    outcome !== "fallback" &&
    outcome !== "refused"
  ) {
    throw invalidAnswer(`unknown outcome ${JSON.stringify(outcome)}.`);
  }
  const detail = json.outcome_detail;
  if (typeof detail !== "string" || !OUTCOME_DETAILS[outcome as AnswerOutcome].includes(detail)) {
    throw invalidAnswer(`outcome_detail ${JSON.stringify(detail)} is not in the ${String(outcome)} row.`);
  }
  if (!Array.isArray(json.blocks) || json.blocks.length === 0) {
    throw invalidAnswer("blocks must be non-empty.");
  }
  const evidenceRaw = json.evidence ?? [];
  if (!Array.isArray(evidenceRaw)) {
    throw invalidAnswer("evidence must be an array.");
  }
  return {
    schema_version: "answer/1.0",
    answer_id: answerId,
    kind,
    language,
    language_review: review,
    outcome,
    outcome_detail: detail,
    synthetic: asBoolean(json.synthetic, "synthetic"),
    question: copyQuestion(json.question ?? null),
    blocks: (json.blocks as unknown[]).map((entry, index) => copyBlock(entry, index)),
    evidence: (evidenceRaw as unknown[]).map((entry, index) => copyEvidence(entry, index)),
    safety: copySafety(json.safety),
    grounding: copyGrounding(json.grounding),
    provenance: copyProvenance(json.provenance ?? {}),
  };
}
