import type { MouseEvent } from "react";
import { useT } from "../../i18n";
import type { Answer } from "./types";
import { useEvidenceDrawer } from "./EvidenceDrawerContext";

/**
 * One citation chip (Phase 15, D-13): `<button class="cite-chip">` with an
 * `aria-label` of `{n}` plus title and year. Enter, Space or click calls
 * `openEvidence` with `answerKey`, `n`, `answer` and the invoking chip.
 */
export function CitationChip({
  answerKey,
  answer,
  n,
}: {
  answerKey: string;
  answer: Answer;
  n: number;
}) {
  const t = useT();
  const { openEvidence } = useEvidenceDrawer();
  const item = answer.evidence.find((entry) => entry.n === n);
  const label = t("evidence.chip_aria", {
    n,
    title: item?.title ?? "",
    year: item?.year ?? "",
  });

  const open = (invoker: HTMLElement | null) => {
    openEvidence({ answerKey, n, answer, invoker });
  };

  return (
    <button
      type="button"
      className="cite-chip"
      aria-label={label}
      data-testid={`cite-chip-${n}`}
      onClick={(event: MouseEvent<HTMLButtonElement>) => open(event.currentTarget)}
    >
      [{n}]
    </button>
  );
}

/**
 * One merged cite segment: adjacent cites merged by `mergeAdjacentCites`
 * render one button per number (`[1, 3]` gives two buttons).
 */
export function CitationChips({ answerKey, answer, cites }: { answerKey: string; answer: Answer; cites: number[] }) {
  return (
    <>
      {cites.map((n) => (
        <CitationChip key={n} answerKey={answerKey} answer={answer} n={n} />
      ))}
    </>
  );
}
