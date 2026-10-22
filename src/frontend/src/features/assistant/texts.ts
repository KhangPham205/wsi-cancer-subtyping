import type { SafetyTextsPayload } from "../../services/api";

/**
 * Backend-text lookup (Phase 15, D-35): the same single-pass `{name}`
 * substitution as Phase 10's `safetyText`, over the merged safety-texts
 * payload. The result is always rendered as a text node, never as HTML.
 */
export function bt(
  texts: SafetyTextsPayload | Record<string, string> | null | undefined,
  key: string,
  vars?: Record<string, string | number>,
): string | null {
  const table =
    texts === null || texts === undefined
      ? null
      : "texts" in texts
        ? (texts as SafetyTextsPayload).texts
        : (texts as Record<string, string>);
  if (table === null || !Object.prototype.hasOwnProperty.call(table, key)) {
    return null;
  }
  const template = table[key];
  if (typeof template !== "string") {
    return null;
  }
  if (!vars) {
    return template;
  }
  return template.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (token, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : token,
  );
}
