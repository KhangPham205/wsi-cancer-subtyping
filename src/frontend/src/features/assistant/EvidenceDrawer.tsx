import { useEffect, useRef, useState } from "react";
import { useLang, useT } from "../../i18n";
import { formatDateTime, formatInteger, formatNumber } from "../../i18n/format";
import { useSafetyTexts } from "../../i18n/safetyTexts";
import { getEvidenceChunk } from "../../services/assistantApi";
import { bt } from "./texts";
import type { Answer, EvidenceItem } from "./types";
import { useEvidenceDrawer } from "./EvidenceDrawerContext";

/**
 * Non-modal evidence drawer (Phase 15, D-16/D-17/D-18): an `<aside>`
 * listing every item of the invoking answer, scrolled to item `n`.
 * Snippets print verbatim in the source language; attribution strings print
 * verbatim from the contract; shared strings come from backend texts.
 * Esc or the close button returns focus to the invoking chip.
 */
export function EvidenceDrawer() {
  const { state, closeEvidence } = useEvidenceDrawer();
  const t = useT();
  const [lang] = useLang();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const itemRefs = useRef(new Map<number, HTMLElement>());

  const answer = state.open ? state.answer : null;
  const textsState = useSafetyTexts(answer?.language ?? lang);
  const texts = textsState.texts?.texts ?? null;

  useEffect(() => {
    if (state.open) {
      headingRef.current?.focus();
      const item = itemRefs.current.get(state.n);
      // jsdom has no scrollIntoView; the guard keeps the vitest path green.
      item?.scrollIntoView?.({ block: "nearest" });
    }
  }, [state.open, state.answerKey, state.n]);

  if (!state.open || answer === null) {
    return null;
  }

  const close = () => {
    const invoker = state.invoker;
    closeEvidence();
    invoker?.focus();
  };

  return (
    <aside
      aria-labelledby="evidence-drawer-title"
      data-testid="evidence-drawer"
      className="evidence-drawer"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          close();
        }
      }}
    >
      <div className="evidence-drawer__head">
        <h3 id="evidence-drawer-title" ref={headingRef} tabIndex={-1}>
          {t("evidence.drawer_title")}
        </h3>
        <button type="button" className="evidence-drawer__close" onClick={close} aria-label={t("evidence.drawer_close")}>
          ×
        </button>
      </div>
      <ol className="evidence-drawer__list">
        {answer.evidence.map((item) => (
          <EvidenceDrawerItem
            key={item.n}
            item={item}
            answer={answer}
            texts={texts}
            highlighted={item.n === state.n}
            register={(element) => {
              if (element !== null) {
                itemRefs.current.set(item.n, element);
              } else {
                itemRefs.current.delete(item.n);
              }
            }}
          />
        ))}
      </ol>
    </aside>
  );
}

function EvidenceDrawerItem({
  item,
  answer,
  texts,
  highlighted,
  register,
}: {
  item: EvidenceItem;
  answer: Answer;
  texts: Record<string, string> | null;
  highlighted: boolean;
  register: (element: HTMLElement | null) => void;
}) {
  const t = useT();
  const [lang] = useLang();
  const [revoked, setRevoked] = useState(false);
  const indexVersion = answer.provenance.index_version;
  const chunkId = item.chunk_id;

  useEffect(() => {
    let cancelled = false;
    setRevoked(false);
    if (indexVersion === null || indexVersion === undefined) {
      return () => {
        cancelled = true;
      };
    }
    void getEvidenceChunk(indexVersion, chunkId, answer.language).then(
      (chunk) => {
        if (!cancelled && chunk.source_status === "revoked") {
          setRevoked(true);
        }
      },
      () => {
        // Silent and non-blocking, including the fixture-mode 404 (D-17).
      },
    );
    return () => {
      cancelled = true;
    };
  }, [indexVersion, chunkId, answer.language]);

  const showTranslationNotice = answer.language === "vi" && item.attribution.translation_notice !== null;
  const showOriginalLanguage =
    item.language !== null && item.language !== answer.language;
  const originalLanguageNote =
    bt(texts, "attribution.original_language", { language_name: item.language as string }) ??
    t("evidence.original_language", { language: item.language as string });

  return (
    <li
      data-testid={`evidence-item-${item.n}`}
      className={highlighted ? "evidence-item evidence-item--highlighted" : "evidence-item"}
      ref={register}
    >
      <h4 className="evidence-item__title">
        [{item.n}] {item.title} — {item.publisher}, {item.year ?? "—"}
      </h4>
      <div className="evidence-item__context">
        {[item.section, item.guideline_context].filter((part) => part !== null && part !== "").join(" · ")}
      </div>
      <div className="evidence-item__licence">
        {item.licence.url !== null ? (
          <a href={item.licence.url} target="_blank" rel="noopener noreferrer">
            {item.licence.label}
          </a>
        ) : (
          <span>{item.licence.label}</span>
        )}
      </div>
      {item.snippet !== null ? (
        <blockquote className="evidence-item__snippet" lang={item.language ?? answer.language}>
          {item.snippet}
        </blockquote>
      ) : (
        <p className="evidence-item__withheld">
          {bt(texts, "evidence.grounding_only") ?? "evidence.grounding_only"}
        </p>
      )}
      {showOriginalLanguage ? (
        <p className="evidence-item__original-language">{originalLanguageNote}</p>
      ) : null}
      {item.attribution.citation !== null ? (
        <p className="evidence-item__citation">{item.attribution.citation}</p>
      ) : null}
      <p className="evidence-item__credit">{item.attribution.credit_line}</p>
      {showTranslationNotice ? (
        <p className="evidence-item__notice">{item.attribution.translation_notice}</p>
      ) : null}
      {item.attribution.no_endorsement !== null ? (
        <p className="evidence-item__notice">{item.attribution.no_endorsement}</p>
      ) : null}
      {item.attribution.as_at !== null ? (
        <p className="evidence-item__as-at">{item.attribution.as_at}</p>
      ) : null}
      <p className="evidence-item__meta">
        {item.retrieved_at !== null ? formatDateTime(item.retrieved_at, lang) : "—"}
        {item.source_version !== null ? ` · ${item.source_version}` : ""}
      </p>
      {item.url !== null ? (
        <p className="evidence-item__link">
          <a href={item.url} target="_blank" rel="noopener noreferrer">
            {item.url}
          </a>
        </p>
      ) : null}
      <p className="evidence-item__signals">
        rank {formatInteger(item.retrieval.rank, lang)} · score {formatNumber(item.retrieval.score, lang, { fractionDigits: 2 })} ·{" "}
        {item.retrieval.method}
        {item.retrieval.facet_id !== null ? ` · ${item.retrieval.facet_id}` : ""}
      </p>
      {item.kg_path.length === 3 ? (
        <p className="evidence-item__kg">
          {item.kg_path[0]} → {item.kg_path[1]} → {item.kg_path[2]}
        </p>
      ) : null}
      <p className="evidence-item__ids">
        <code>{item.doc_id ?? "—"}</code> <code>{item.chunk_id}</code>{" "}
        <CopyButton text={`${item.doc_id ?? ""} ${item.chunk_id}`.trim()} />
      </p>
      {item.fixture ? (
        <p className="evidence-item__fixture">{bt(texts, "evidence.fixture_warning") ?? "evidence.fixture_warning"}</p>
      ) : null}
      {revoked ? (
        <p className="evidence-item__revoked">{bt(texts, "evidence.source_revoked") ?? "evidence.source_revoked"}</p>
      ) : null}
    </li>
  );
}

function CopyButton({ text }: { text: string }) {
  const t = useT();
  return (
    <button
      type="button"
      className="evidence-item__copy"
      aria-label={t("evidence.copy_ids")}
      onClick={() => {
        try {
          const result = navigator.clipboard?.writeText(text);
          (result as Promise<void> | undefined)?.catch(() => {
            // Clipboard errors are ignored (D-16).
          });
        } catch {
          // Clipboard errors are ignored (D-16).
        }
      }}
    >
      ⧉
    </button>
  );
}
