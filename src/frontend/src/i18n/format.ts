/**
 * Locale-aware number formatting: the one place model-confidence percentages are rendered (D-43, R-44, XR-11).
 *
 * `formatPercent` is the TypeScript twin of `wsi_ai.inference.results.format_confidence_percent`. The Screening
 * tab, the Insight and the PDF must never show different numbers for the same probability, so no other module
 * uses the Intl percent style (a repo grep in the plan verification enforces that).
 */

export type Lang = "en" | "vi";

const LOCALES: Record<Lang, string> = { en: "en-US", vi: "vi-VN" };

function locale(lang: Lang): string {
  return LOCALES[lang] ?? LOCALES.en;
}

/**
 * Format a probability in [0, 1] as a percentage string (EN "87.4%", VI "87,4%").
 *
 * Semantics: the exact binary value of the IEEE-754 double is multiplied by 100 and rounded half-up to
 * `digits` decimals (Python: `Decimal(value) * 100` quantised with `ROUND_HALF_UP`). A bare `Intl.NumberFormat`
 * cannot be used on its own: ICU rounds the *shortest round-trip decimal* of the double, so 0.6785 would render
 * 67.9% (exact binary is just below the half: 67.8%) and -0 would render "-0.0%". `Number.prototype.toFixed`
 * rounds the exact binary value (ties pick the larger candidate, which is half-up for v >= 0) and maps -0 to
 * "0.000"; pre-quantising to `digits + 2` decimals therefore makes Intl only responsible for the separator and
 * the percent sign, because its own rounding is then a no-op.
 *
 * Throws RangeError for anything that is not a finite number in [0, 1], mirroring the Python ValueError.
 */
export function formatPercent(v: number, lang: Lang, digits = 1): string {
  if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > 1) {
    throw new RangeError(`formatPercent expects a finite probability in [0, 1], got ${String(v)}.`);
  }
  return new Intl.NumberFormat(locale(lang), {
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(v.toFixed(digits + 2)));
}

export interface FormatNumberOptions {
  /** Maximum significant digits (for example 3 for the attention tooltip value). */
  significantDigits?: number;
  /** Fixed fraction digits (min = max). Ignored when `significantDigits` is given. */
  fractionDigits?: number;
  /** Set false to drop the thousands separator (file sizes such as "1024.0 KB" keep their pre-i18n EN shape). Default true. */
  grouping?: boolean;
}

/** Plain decimal number (never a percent: attention values are not probabilities). */
export function formatNumber(v: number, lang: Lang, opts: FormatNumberOptions = {}): string {
  if (!Number.isFinite(v)) {
    throw new RangeError(`formatNumber expects a finite number, got ${String(v)}.`);
  }
  const options: Intl.NumberFormatOptions = {};
  if (opts.significantDigits !== undefined) {
    options.maximumSignificantDigits = opts.significantDigits;
  } else if (opts.fractionDigits !== undefined) {
    options.minimumFractionDigits = opts.fractionDigits;
    options.maximumFractionDigits = opts.fractionDigits;
  }
  if (opts.grouping === false) {
    options.useGrouping = false;
  }
  return new Intl.NumberFormat(locale(lang), options).format(v);
}

/** Integer count (patch counts, coordinates), rounded to the nearest integer. */
export function formatInteger(v: number, lang: Lang): string {
  if (!Number.isFinite(v)) {
    throw new RangeError(`formatInteger expects a finite number, got ${String(v)}.`);
  }
  return new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 0 }).format(v);
}

/** ISO-8601 timestamp as a short local date and time; an unparsable value is returned unchanged. */
export function formatDateTime(iso: string, lang: Lang): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat(locale(lang), { dateStyle: "medium", timeStyle: "short" }).format(date);
}
