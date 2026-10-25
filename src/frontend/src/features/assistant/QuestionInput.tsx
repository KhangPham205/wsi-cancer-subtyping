import { useT } from "../../i18n";

/**
 * Follow-up question input (Phase 15, D-26).
 *
 * The counter uses `[...value.normalize("NFC")].length`, which equals
 * Python `len` on the NFC string — the measure the API enforces (422
 * `question_too_long` above the limit, pydantic bound 2000). There is no
 * `maxLength` attribute, so an over-long paste stays visible and shows
 * `qa.question_too_long` instead of being clipped. Ask is disabled when
 * the question is empty or over the limit, while the input is locked, at
 * the turn limit, or when the caller disables asking (availability).
 */
export interface QuestionInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  questionMaxChars: number;
  maxTurns: number;
  turnCount: number;
  /** True while a submit POST, a 202 poll, or any queued/running turn exists. */
  locked: boolean;
  /** True when the D-31 availability matrix disables asking. */
  askDisabled: boolean;
}

/** NFC code-point length — the API's `len(unicodedata.normalize("NFC", q))`. */
export function nfcLength(value: string): number {
  return [...value.normalize("NFC")].length;
}

export function QuestionInput({
  value,
  onChange,
  onSubmit,
  questionMaxChars,
  maxTurns,
  turnCount,
  locked,
  askDisabled,
}: QuestionInputProps) {
  const t = useT();
  const count = nfcLength(value);
  const over = count > questionMaxChars;
  const limitReached = turnCount >= maxTurns;
  const empty = value.trim() === "";
  const disabled = empty || over || locked || limitReached || askDisabled;

  return (
    <div className="qa-input">
      <label className="qa-input__label" htmlFor="qa-question">
        {t("qa.question_label")}
      </label>
      <input
        id="qa-question"
        data-testid="qa-input"
        className="qa-input__field"
        type="text"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={locked}
        aria-describedby="qa-counter"
      />
      <div className="qa-input__meta">
        <span
          id="qa-counter"
          data-testid="qa-counter"
          className={over ? "qa-counter qa-counter--over" : "qa-counter"}
        >
          {t("qa.counter", { count, max: questionMaxChars })}
        </span>
        <button
          type="button"
          data-testid="qa-ask"
          className="processing-btn"
          disabled={disabled}
          onClick={onSubmit}
        >
          {t("qa.ask")}
        </button>
      </div>
      {over ? (
        <p className="error qa-input__error" role="alert" data-testid="qa-too-long">
          {t("qa.question_too_long", { max: questionMaxChars })}
        </p>
      ) : null}
    </div>
  );
}
