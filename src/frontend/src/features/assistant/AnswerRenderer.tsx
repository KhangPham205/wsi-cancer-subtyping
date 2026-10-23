import { useT } from "../../i18n";
import { hoistEmergencyFirst, mergeAdjacentCites } from "./answerModel";
import type { Answer, AnswerSegment } from "./types";
import { CitationChips } from "./CitationChip";

/**
 * Cited-answer renderer (Phase 15, D-12): text segments become React text
 * nodes, `cite` segments become `CitationChip`s. There is no HTML-string
 * rendering, no innerHTML assignment and no markdown renderer:
 * XSS-by-construction. Blocks render in contract order with
 * `hoistEmergencyFirst` applied defensively.
 */
export function AnswerRenderer({ answer, answerKey }: { answer: Answer; answerKey: string }) {
  const terminal = answer.outcome === "fallback" || answer.outcome === "refused";
  const known = new Set(answer.evidence.map((item) => item.n));

  const renderSegment = (segment: AnswerSegment, key: string | number) => {
    if ("text" in segment) {
      return <span key={key}>{segment.text}</span>;
    }
    if ("cite_model" in segment) {
      return (
        <CiteModelTag key={key} />
      );
    }
    if (terminal) {
      return <span key={key}>[{segment.cite.join(", ")}]</span>;
    }
    const missing = segment.cite.filter((n) => !known.has(n));
    if (missing.length > 0) {
      console.warn(`AnswerRenderer: cites missing from evidence: ${missing.join(", ")}.`);
      return <span key={key}>[{segment.cite.join(", ")}]</span>;
    }
    return <CitationChips key={key} answerKey={answerKey} answer={answer} cites={segment.cite} />;
  };

  return (
    <div className="answer-renderer" lang={answer.language} data-testid="answer-renderer">
      {hoistEmergencyFirst(answer.blocks).map((block) => {
        if (block.type === "bullets" && block.items !== null) {
          return (
            <div key={block.block_id} className="answer-block answer-block--bullets">
              {block.title !== null ? <h4>{block.title}</h4> : null}
              <ul>
                {block.items.map((row, rowIndex) => (
                  // eslint-disable-next-line react/no-array-index-key
                  <li key={rowIndex}>
                    {mergeAdjacentCites(row).map((segment, segmentIndex) =>
                      // eslint-disable-next-line react/no-array-index-key
                      renderSegment(segment, segmentIndex),
                    )}
                  </li>
                ))}
              </ul>
            </div>
          );
        }
        const segments = block.segments !== null ? mergeAdjacentCites(block.segments) : [];
        if (block.type === "callout") {
          return (
            <div
              key={block.block_id}
              role="note"
              data-variant={block.variant ?? undefined}
              data-role={block.role}
              {...(block.variant === "synthetic" ? { "data-testid": "synthetic-watermark" } : {})}
              className="answer-callout"
            >
              {block.title !== null ? <h4>{block.title}</h4> : null}
              <p>{segments.map((segment, segmentIndex) => renderSegment(segment, segmentIndex))}</p>
            </div>
          );
        }
        return (
          <div key={block.block_id} className="answer-block answer-block--paragraph">
            {block.title !== null ? <h4>{block.title}</h4> : null}
            <p>{segments.map((segment, segmentIndex) => renderSegment(segment, segmentIndex))}</p>
          </div>
        );
      })}
    </div>
  );
}

function CiteModelTag() {
  const t = useT();
  return (
    <span className="cite-model" aria-label={t("evidence.model_ref_aria")}>
      [M]
    </span>
  );
}
