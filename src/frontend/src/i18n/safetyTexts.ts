/**
 * Backend-owned safety texts (D-46): a per-language session cache and the React hook on top of it.
 *
 * The texts are fetched once per language per session. A failed request is evicted so a later mount retries.
 * A response for a language that is no longer selected never reaches the rendered state (T-10-15-02).
 * Texts are plain strings meant to be rendered as React text nodes, never as HTML (T-10-15-03).
 */

import { useEffect, useState } from "react";
import { fetchSafetyTexts } from "../services/api";
import type { SafetyTextsPayload } from "../services/api";
import type { Lang } from "./format";

const cache = new Map<Lang, Promise<SafetyTextsPayload>>();

function loadSafetyTexts(lang: Lang): Promise<SafetyTextsPayload> {
  const existing = cache.get(lang);
  if (existing) {
    return existing;
  }
  const request: Promise<SafetyTextsPayload> = fetchSafetyTexts(lang).catch((error: unknown) => {
    if (cache.get(lang) === request) {
      cache.delete(lang);
    }
    throw error;
  });
  cache.set(lang, request);
  return request;
}

/** Forget every cached language. For tests only. */
export function resetSafetyTextsCache(): void {
  cache.clear();
}

export interface SafetyTextsState {
  status: "loading" | "ready" | "error";
  texts: SafetyTextsPayload | null;
  error: Error | null;
}

interface Settled {
  lang: Lang;
  texts: SafetyTextsPayload | null;
  error: Error | null;
}

/** Safety texts for `lang`. The returned texts always belong to `lang`; while another language is settling the status is "loading". */
export function useSafetyTexts(lang: Lang): SafetyTextsState {
  const [settled, setSettled] = useState<Settled | null>(null);

  useEffect(() => {
    let cancelled = false;
    loadSafetyTexts(lang).then(
      (texts) => {
        if (!cancelled) {
          setSettled({ lang, texts, error: null });
        }
      },
      (error: unknown) => {
        if (!cancelled) {
          setSettled({ lang, texts: null, error: error instanceof Error ? error : new Error(String(error)) });
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [lang]);

  if (!settled || settled.lang !== lang) {
    return { status: "loading", texts: null, error: null };
  }
  if (settled.texts) {
    return { status: "ready", texts: settled.texts, error: null };
  }
  return { status: "error", texts: null, error: settled.error };
}

/** The template for `key` with `{name}` tokens filled (unknown tokens stay visible), or null when the key is missing. */
export function safetyText(
  payload: SafetyTextsPayload | null | undefined,
  key: string,
  vars?: Record<string, string | number>,
): string | null {
  if (!payload || !Object.prototype.hasOwnProperty.call(payload.texts, key)) {
    return null;
  }
  const template = payload.texts[key];
  if (!vars) {
    return template;
  }
  return template.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (token, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : token,
  );
}
