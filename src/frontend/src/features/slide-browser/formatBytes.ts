import { formatNumber } from "../../i18n";
import type { Lang } from "../../i18n";

/** Human-readable size. EN output is unchanged from before the i18n migration (no thousands separator); VI uses its decimal comma. */
export function formatBytes(n: number, lang: Lang = "en"): string {
  if (n < 1024) return `${n} B`;
  const fixed = (value: number, fractionDigits: number) =>
    formatNumber(value, lang, { fractionDigits, grouping: false });
  if (n < 1024 * 1024) return `${fixed(n / 1024, 1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${fixed(n / 1024 / 1024, 1)} MB`;
  return `${fixed(n / 1024 / 1024 / 1024, 2)} GB`;
}
