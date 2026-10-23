import type { Answer } from "./types";
import type { BadgeKey } from "./answerModel";
import type { Badges } from "./answerModel";

/**
 * Outcome badge (Phase 15, D-28): colour paired with the backend
 * `badges.<key>.{label, description}` text (the PDF prints the same
 * strings). `texts` is the merged safety-texts payload slice passed down
 * by the owner — the badge never composes wording itself.
 *
 * A repaired (`safety_edited`) answer additionally expands into a
 * `<details>` list of the backend `rule_messages.*` texts for
 * `safety.rules_applied[].message_key`; an unknown key falls back to the
 * `badges.safety_edited.description` text. Removed text never appears —
 * the contract does not carry it.
 */
export function OutcomeBadge({
  badges,
  texts,
  answer,
}: {
  badges: Badges;
  texts: Record<string, string>;
  answer?: Answer;
}) {
  const rendered: string[] = [];
  if (badges.primary !== null) {
    rendered.push(badges.primary);
  }
  if (badges.synthetic) {
    rendered.push("synthetic");
  }
  if (rendered.length === 0) {
    return null;
  }
  return (
    <div className="outcome-badges" data-testid="outcome-badges">
      {rendered.map((key) => (
        <OutcomeBadgeChip key={key} badgeKey={key as BadgeKey | "synthetic"} texts={texts} />
      ))}
      {badges.primary === "safety_edited" && answer !== undefined ? (
        <RuleExpander answer={answer} texts={texts} />
      ) : null}
    </div>
  );
}

function OutcomeBadgeChip({ badgeKey, texts }: { badgeKey: BadgeKey | "synthetic"; texts: Record<string, string> }) {
  const label = texts[`badges.${badgeKey}.label`] ?? badgeKey;
  const description = texts[`badges.${badgeKey}.description`] ?? "";
  return (
    <span className={`outcome-badge outcome-badge--${badgeKey}`} data-testid={`outcome-badge-${badgeKey}`}>
      <span className="outcome-badge__glyph" aria-hidden="true">
        ●
      </span>{" "}
      <span className="outcome-badge__label">{label}</span>
      {description !== "" ? <span className="outcome-badge__description">{description}</span> : null}
    </span>
  );
}

function RuleExpander({ answer, texts }: { answer: Answer; texts: Record<string, string> }) {
  const fallback = texts["badges.safety_edited.description"] ?? "safety_edited";
  const messages = answer.safety.rules_applied.map((rule, index) => ({
    key: `${rule.rule_id}:${index}`,
    text: texts[rule.message_key] ?? fallback,
  }));
  if (messages.length === 0) {
    return null;
  }
  return (
    <details className="outcome-badge__rules" data-testid="outcome-badge-rules">
      <summary className="outcome-badge__rules-summary">{texts["badges.safety_edited.label"] ?? "safety_edited"}</summary>
      <ul>
        {messages.map((message) => (
          <li key={message.key}>{message.text}</li>
        ))}
      </ul>
    </details>
  );
}
