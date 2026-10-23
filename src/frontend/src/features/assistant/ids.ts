import { ApiError } from "../../services/api";

/**
 * Assistant ID patterns (Phase 15, D-09): every identifier consumed by the
 * assistant UI is `^prefix_[0-9a-f]{16}$` (R-17). An invalid ID throws
 * `ApiError("Invalid id", "invalid_id", 0)` before any fetch is built.
 */
export const ID_PATTERNS = {
  inf: /^inf_[0-9a-f]{16}$/,
  ins: /^ins_[0-9a-f]{16}$/,
  ans: /^ans_[0-9a-f]{16}$/,
  conv: /^conv_[0-9a-f]{16}$/,
  qa: /^qa_[0-9a-f]{16}$/,
  rep: /^rep_[0-9a-f]{16}$/,
  idx: /^idx_[0-9a-f]{16}$/,
  chk: /^chk_[0-9a-f]{16}$/,
} as const;

export type AssistantIdKind = keyof typeof ID_PATTERNS;

/** Guard one assistant ID; returns it unchanged when valid. */
export function assertAssistantId(kind: AssistantIdKind, id: string): string {
  const pattern = ID_PATTERNS[kind];
  if (typeof id !== "string" || !pattern.test(id)) {
    throw new ApiError("Invalid id", "invalid_id", 0);
  }
  return id;
}
