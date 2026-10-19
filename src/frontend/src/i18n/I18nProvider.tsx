import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { en } from "./en";
import type { MessageKey } from "./en";
import type { Lang } from "./format";
import { vi } from "./vi";

/** localStorage key holding the chosen UI language (D-41). */
export const LANG_STORAGE_KEY = "wsi.lang";

const LANGUAGES: readonly Lang[] = ["en", "vi"];
const DEFAULT_LANG: Lang = "en";
const CATALOGUES: Record<Lang, Record<MessageKey, string>> = { en, vi };

export type TranslateFn = (key: MessageKey, vars?: Record<string, string | number>) => string;

function isLang(value: unknown): value is Lang {
  return typeof value === "string" && (LANGUAGES as readonly string[]).includes(value);
}

/** Stored language, validated against the allowlist; any storage failure or unknown value yields EN (T-10-07-01). */
function readStoredLang(): Lang {
  try {
    const stored = window.localStorage.getItem(LANG_STORAGE_KEY);
    return isLang(stored) ? stored : DEFAULT_LANG;
  } catch {
    return DEFAULT_LANG;
  }
}

function translate(lang: Lang, key: MessageKey, vars?: Record<string, string | number>): string {
  const template = CATALOGUES[lang][key] ?? CATALOGUES[DEFAULT_LANG][key] ?? key;
  if (!vars) {
    return template;
  }
  // Missing variables leave the literal {name} token visible. The result is rendered as React text, never HTML (T-10-07-02).
  return template.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (token, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : token,
  );
}

interface I18nContextValue {
  lang: Lang;
  setLang: (lang: Lang) => void;
}

// Without a provider the context is EN with a no-op setter, so components rendered bare in tests keep working.
const I18nContext = createContext<I18nContextValue>({ lang: DEFAULT_LANG, setLang: () => undefined });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(readStoredLang);
  const langRef = useRef(lang);
  langRef.current = lang;

  const setLang = useCallback((next: Lang) => {
    if (!isLang(next) || next === langRef.current) {
      return;
    }
    try {
      window.localStorage.setItem(LANG_STORAGE_KEY, next);
    } catch {
      // Persistence is best effort; the in-memory choice still applies.
    }
    langRef.current = next;
    setLangState(next);
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo(() => ({ lang, setLang }), [lang, setLang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/** Translate function for the current language; its identity only changes when the language does. */
export function useT(): TranslateFn {
  const { lang } = useContext(I18nContext);
  return useMemo<TranslateFn>(() => (key, vars) => translate(lang, key, vars), [lang]);
}

export function useLang(): [Lang, (lang: Lang) => void] {
  const { lang, setLang } = useContext(I18nContext);
  return [lang, setLang];
}
