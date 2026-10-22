import type { BadgeKey } from "./answerModel";
import type { Badges } from "./answerModel";

/**
 * Outcome badge (Phase 15, D-28): colour paired with the backend
 * `badges.<key>.{label, description}` text (the PDF prints the same
 * strings). `texts` is the merged safety-texts payload slice passed down
 * by the owner — the badge never composes wording itself.
 */
export function OutcomeBadge({ badges, texts }: { badges: Badges; texts: Record<string, string> }) {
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
