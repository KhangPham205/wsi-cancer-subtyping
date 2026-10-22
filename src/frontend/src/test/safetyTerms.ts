/**
 * Test-only helper: the backend-owned D-37 term lists, applied to frontend strings.
 *
 * It reads `safety_texts.v0.yaml` from `src/ai` through a raw import (the file is JSON-compatible, a backend test
 * pins that), so the frontend never keeps a copy of the lists. Production code must never import this module.
 */

import safetyTextsRaw from "../../../ai/wsi_ai/generation/texts/safety_texts.v0.yaml?raw";
import type { Lang } from "../i18n/format";

interface TermLists {
  allowed_negations: Record<Lang, string[]>;
  allowed_data_terms: Record<Lang, string[]>;
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function loadLists(): TermLists {
  const parsed = JSON.parse(safetyTextsRaw) as Partial<Record<keyof TermLists, Partial<Record<Lang, unknown>>>>;
  for (const section of ["allowed_negations", "allowed_data_terms"] as const) {
    const lists = parsed[section];
    for (const lang of ["en", "vi"] as const) {
      if (!lists || !isStringList(lists[lang])) {
        throw new Error(`safety_texts.v0.yaml: ${section}.${lang} is missing or not a string list`);
      }
    }
  }
  const lists = parsed as unknown as TermLists;
  // A check against an empty list could pass vacuously, so the language the checks rely on must have entries.
  if (lists.allowed_negations.en.length === 0 || lists.allowed_data_terms.en.length === 0) {
    throw new Error("safety_texts.v0.yaml: the EN allowed_negations and allowed_data_terms lists must not be empty");
  }
  return lists;
}

const LISTS = loadLists();

/** D-37 EN forbidden terms (authored text). */
export const FORBIDDEN_EN = /\b(diagnos\w*|detected|severity|severe|stag(e|ing)|risk|certain\w*)\b/gi;

/** D-37 VI forbidden terms (the list itself is UNVERIFIED). */
export const FORBIDDEN_VI: readonly string[] = ["chẩn đoán", "giai đoạn", "mức độ nặng", "nguy cơ"];

/** Fragments in which a forbidden term may appear, because the text negates it. */
export function allowedNegations(lang: Lang): string[] {
  return [...LISTS.allowed_negations[lang]];
}

/** Regex sources for data the phase does not author (card fields, the pipeline disclaimer, About-data constants). */
export function allowedDataTerms(lang: Lang): string[] {
  return [...LISTS.allowed_data_terms[lang]];
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Forbidden-term hits left in `text` after the language's allowed negations are removed and, when `dataTerms`
 * is set, after every allowed data-term pattern match is removed too.
 */
export function findForbidden(text: string, lang: Lang, opts: { dataTerms?: boolean } = {}): string[] {
  let rest = text.normalize("NFC");
  for (const fragment of LISTS.allowed_negations[lang]) {
    rest = rest.replace(new RegExp(escapeRegExp(fragment.normalize("NFC")), "gi"), " ");
  }
  if (opts.dataTerms) {
    for (const pattern of LISTS.allowed_data_terms[lang]) {
      rest = rest.replace(new RegExp(pattern, "gi"), " ");
    }
  }
  if (lang === "en") {
    return Array.from(rest.matchAll(FORBIDDEN_EN), (match) => match[0]);
  }
  const lowered = rest.toLowerCase();
  return FORBIDDEN_VI.filter((term) => lowered.includes(term));
}
