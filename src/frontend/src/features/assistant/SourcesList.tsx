import type { MouseEvent } from "react";
import { useT } from "../../i18n";
import type { Answer } from "./types";
import { useEvidenceDrawer } from "./EvidenceDrawerContext";

/**
 * Numbered source list under every answer (Phase 15, D-14): built from
 * `evidence[]` only. `attribution.citation` prints verbatim, then
 * publisher · year · licence badge (`licence.label`). Uncited items live
 * under `evidence.retrieved_not_cited`. A click opens the drawer.
 */
export function SourcesList({ answer, answerKey }: { answer: Answer; answerKey: string }) {
  const t = useT();
  const { openEvidence } = useEvidenceDrawer();
  const cited = answer.evidence.filter((item) => item.cited);
  const uncited = answer.evidence.filter((item) => !item.cited);

  const open = (n: number) => (event: MouseEvent<HTMLButtonElement>) => {
    openEvidence({ answerKey, n, answer, invoker: event.currentTarget });
  };

  const row = (item: (typeof answer.evidence)[number]) => (
    <li key={item.n} className="sources-list__item" data-testid={`source-item-${item.n}`}>
      <button type="button" className="sources-list__open" onClick={open(item.n)} aria-label={`[${item.n}] ${item.title}`}>
        <span className="sources-list__citation">{item.attribution.citation ?? item.title}</span>
      </button>
      <span className="sources-list__meta">
        {item.publisher} · {item.year ?? "—"}
      </span>
      <span className="licence-badge">{item.licence.label}</span>
    </li>
  );

  return (
    <div className="sources-list" data-testid="sources-list">
      <ol className="sources-list__cited">{cited.map(row)}</ol>
      {uncited.length > 0 ? (
        <div className="sources-list__uncited">
          <h4>{t("evidence.retrieved_not_cited")}</h4>
          <ol>{uncited.map(row)}</ol>
        </div>
      ) : null}
    </div>
  );
}
