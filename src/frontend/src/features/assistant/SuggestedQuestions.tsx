import { useT } from "../../i18n";
import { UnverifiedMark } from "../screening/UnverifiedMark";
import type { SuggestedQuestion } from "./types";

/**
 * Suggested follow-up questions (Phase 15, D-25).
 *
 * Rendered in API order — the paper's `next_steps` and `tests` questions
 * come first. A click fills the input without sending; the caller remembers
 * the `suggested_key` and drops it on any edit. VI items with
 * `unverified: true` carry `UnverifiedMark` (reviewed in Q-F, UI-05).
 */
export interface SuggestedQuestionsProps {
  questions: SuggestedQuestion[];
  onSelect: (text: string, key: string) => void;
}

export function SuggestedQuestions({ questions, onSelect }: SuggestedQuestionsProps) {
  const t = useT();
  if (questions.length === 0) {
    return null;
  }
  return (
    <section className="qa-suggested" aria-label={t("qa.suggested_title")}>
      <h4 className="qa-suggested__title">{t("qa.suggested_title")}</h4>
      <ul className="qa-suggested__list" data-testid="suggested-questions">
        {questions.map((question) => (
          <li key={question.key}>
            <button
              type="button"
              className="processing-btn qa-suggested__button"
              data-testid={`suggested-${question.key}`}
              onClick={() => onSelect(question.text, question.key)}
            >
              <span>{question.text}</span>
              {question.unverified ? <UnverifiedMark /> : null}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
