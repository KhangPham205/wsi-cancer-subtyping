import { useId } from "react";
import type { ReactNode } from "react";
import { en, formatInteger, formatPercent, safetyText, useLang, useT } from "../../i18n";
import type { Lang, MessageKey, TranslateFn } from "../../i18n";
import type { AttentionSummary, HeatmapLayer, HeatmapNorm, LegendSpec, SafetyTextsPayload } from "../../services/api";
import type { HeatmapController, TopPct } from "./useHeatmap";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The heatmap controls of the Screening tab: switch, layer, scale, opacity, top-%, outlines, legend, concentration statistics and the
 * "association, not localisation" caption (D-39, XAI-03, R-19).
 *
 * - The switch starts off; the PNG is requested by `useHeatmap`, never by this component.
 * - The caption is the backend safety text (`heatmap_note`, or `contribution_note` for a contribution layer). When it is missing the
 *   catalogue "texts unavailable" line is shown instead of an empty caption (the safety content is never silently dropped).
 * - Legend colours come from the summary but only plain hex or rgb() colours are ever put in a style (T-10-25-02).
 * - When the heatmap is unavailable the whole control set is replaced by one box with the reason, with no disabled controls.
 */

export interface HeatmapControlsProps {
  /** The attention summary, or null while it is still loading (the unavailable box does not need it). */
  summary: AttentionSummary | null;
  heatmap: HeatmapController;
  /** Code of `heatmap.reason` from the screening payload; non-null replaces the controls (D-36). */
  unavailableReason: string | null;
  texts: SafetyTextsPayload | null;
}

const TOP_PCTS: readonly TopPct[] = [100, 50, 20, 10];
const CONTRIBUTION_PREFIX = "contribution:";
const NORMS: readonly HeatmapNorm[] = ["rank", "linear"];

/** `#rgb`, `#rrggbb`, `#rrggbbaa` or a plain `rgb()`/`rgba()` colour; anything else never reaches a style attribute. */
const SAFE_COLOUR_RE = /^(#[0-9a-fA-F]{3,8}|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*[0-9.]+\s*)?\))$/;

export function safeStops(spec: LegendSpec | null | undefined): string[] {
  return (spec?.stops ?? []).filter((stop) => typeof stop === "string" && SAFE_COLOUR_RE.test(stop));
}

function gradient(stops: string[]): string | undefined {
  return stops.length >= 2 ? `linear-gradient(to right, ${stops.join(", ")})` : undefined;
}

/** A probability as a percent string, or "–" when the value is not a finite probability (never an invented number). */
function percentOrDash(value: number, lang: Lang, digits?: number): string {
  try {
    return formatPercent(Math.min(Math.max(value, 0), 1), lang, digits);
  } catch {
    return "–";
  }
}

function countOrDash(value: number, lang: Lang): string {
  try {
    return formatInteger(value, lang);
  } catch {
    return "–";
  }
}

function reasonText(reason: string, t: TranslateFn): string {
  const key = `heatmap.reason.${reason}`;
  return Object.prototype.hasOwnProperty.call(en, key) ? t(key as MessageKey) : reason;
}

function isUnverified(lang: Lang, texts: SafetyTextsPayload | null, key: string): boolean {
  return lang === "vi" && (texts?.unverified_keys ?? []).includes(key);
}

function contributionClasses(summary: AttentionSummary): string[] {
  if (!summary.has_class_contribution) {
    return [];
  }
  return summary.layers.filter((l) => l.startsWith(CONTRIBUTION_PREFIX)).map((l) => l.slice(CONTRIBUTION_PREFIX.length));
}

interface RowProps {
  label: string;
  htmlFor?: string;
  labelId?: string;
  children: ReactNode;
}

function Row({ label, htmlFor, labelId, children }: RowProps) {
  return (
    <div className="heatmap-row">
      {htmlFor ? (
        <label className="heatmap-row__label" htmlFor={htmlFor}>
          {label}
        </label>
      ) : (
        <span className="heatmap-row__label" id={labelId}>
          {label}
        </span>
      )}
      <div className="heatmap-row__control">{children}</div>
    </div>
  );
}

interface LegendProps {
  summary: AttentionSummary;
  layer: HeatmapLayer;
  norm: HeatmapNorm;
  classes: string[];
  t: TranslateFn;
}

function Legend({ summary, layer, norm, classes, t }: LegendProps) {
  const isContribution = layer.startsWith(CONTRIBUTION_PREFIX);
  const spec = isContribution ? summary.legend.contribution : summary.legend.attention;
  const cls = isContribution ? layer.slice(CONTRIBUTION_PREFIX.length) : "";
  const background = gradient(safeStops(spec));
  const normText = isContribution
    ? t("heatmap.legend.norm_symmetric")
    : norm === "linear"
      ? t("heatmap.legend.norm_linear")
      : t("heatmap.legend.norm_rank");
  const left = isContribution
    ? classes.length > 2
      ? t("heatmap.legend.neg_multiclass")
      : t("heatmap.legend.neg")
    : t("heatmap.legend.low");
  const right = isContribution ? t("heatmap.legend.pos", { class: cls }) : t("heatmap.legend.high");
  return (
    <div className="heatmap-legend" data-testid="heatmap-legend">
      <div
        className={isContribution ? "heatmap-legend__bar heatmap-legend__bar--diverging" : "heatmap-legend__bar"}
        data-testid="heatmap-legend-bar"
        style={background ? { backgroundImage: background } : undefined}
        aria-hidden="true"
      />
      <div className="heatmap-legend__labels screening-caption muted">
        <span>{left}</span>
        <span className="heatmap-legend__norm">{normText}</span>
        <span>{right}</span>
      </div>
    </div>
  );
}

export function HeatmapControls({ summary, heatmap, unavailableReason, texts }: HeatmapControlsProps) {
  const t = useT();
  const [lang] = useLang();
  const baseId = useId();
  const { state, imageStatus } = heatmap;

  if (unavailableReason !== null) {
    return (
      <section className="heatmap-controls" data-testid="heatmap-controls">
        <h3 className="heatmap-controls__title">{t("heatmap.title")}</h3>
        <div className="analysis-unavailable" data-testid="heatmap-unavailable">
          {t("heatmap.unavailable", { reason: reasonText(unavailableReason, t) })}
        </div>
      </section>
    );
  }

  if (summary === null) {
    return (
      <section className="heatmap-controls" data-testid="heatmap-controls">
        <h3 className="heatmap-controls__title">{t("heatmap.title")}</h3>
        <p className="screening-caption muted" role="status" data-testid="heatmap-summary-loading">
          {t("heatmap.loading")}
        </p>
      </section>
    );
  }

  const classes = contributionClasses(summary);
  const isContribution = state.layer.startsWith(CONTRIBUTION_PREFIX);
  const layerOptions: HeatmapLayer[] = ["attention", ...classes.map((c): HeatmapLayer => `${CONTRIBUTION_PREFIX}${c}`)];
  const layerLabel = (layer: HeatmapLayer): string =>
    layer === "attention"
      ? t("heatmap.layer.attention")
      : t("heatmap.layer.contribution", { class: layer.slice(CONTRIBUTION_PREFIX.length) });

  const noteKey = isContribution ? "contribution_note" : "heatmap_note";
  const selectedClass = isContribution ? state.layer.slice(CONTRIBUTION_PREFIX.length) : "";
  const otherClasses = classes.filter((c) => c !== selectedClass);
  const note = safetyText(
    texts,
    noteKey,
    isContribution ? { class_a: selectedClass, class_b: otherClasses.join(", ") } : undefined,
  );

  const stats = summary.stats;
  const opacityText = percentOrDash(state.opacity, lang, 0);
  const toggleLabelId = `${baseId}-toggle`;
  const busy = imageStatus === "loading";

  return (
    <section className="heatmap-controls" data-testid="heatmap-controls">
      <h3 className="heatmap-controls__title">{t("heatmap.title")}</h3>

      <Row label={t("heatmap.toggle")} labelId={toggleLabelId}>
        <button
          type="button"
          role="switch"
          className="heatmap-switch"
          data-testid="heatmap-toggle"
          aria-checked={state.enabled}
          aria-labelledby={toggleLabelId}
          aria-busy={busy ? "true" : undefined}
          onClick={() => heatmap.setEnabled(!state.enabled)}
        >
          <span className="heatmap-switch__thumb" aria-hidden="true" />
        </button>
      </Row>
      {busy && (
        <p className="screening-caption muted" role="status">
          {t("heatmap.loading")}
        </p>
      )}
      {imageStatus === "error" && (
        <p className="screening-caption heatmap-controls__error" role="alert" data-testid="heatmap-image-error">
          {t("heatmap.image_error")}
        </p>
      )}

      <Row label={t("heatmap.layer")} htmlFor={`${baseId}-layer`}>
        <select
          id={`${baseId}-layer`}
          className="analysis-select"
          data-testid="heatmap-layer"
          value={state.layer}
          onChange={(event) => heatmap.setLayer(event.target.value as HeatmapLayer)}
        >
          {layerOptions.map((layer) => (
            <option key={layer} value={layer}>
              {layerLabel(layer)}
            </option>
          ))}
        </select>
      </Row>

      <Row label={t("heatmap.norm")} htmlFor={`${baseId}-norm`}>
        <select
          id={`${baseId}-norm`}
          className="analysis-select"
          data-testid="heatmap-norm"
          value={isContribution ? "rank" : state.norm}
          disabled={isContribution}
          title={isContribution ? t("heatmap.norm_fixed_hint") : undefined}
          onChange={(event) => heatmap.setNorm(event.target.value as HeatmapNorm)}
        >
          {NORMS.map((norm) => (
            <option key={norm} value={norm}>
              {t(norm === "rank" ? "heatmap.norm.rank" : "heatmap.norm.linear")}
            </option>
          ))}
        </select>
        {isContribution && <span className="screening-caption muted">{t("heatmap.norm_fixed_hint")}</span>}
      </Row>

      <Row label={t("heatmap.opacity")} htmlFor={`${baseId}-opacity`}>
        <div className="heatmap-opacity">
          <input
            id={`${baseId}-opacity`}
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={state.opacity}
            data-testid="heatmap-opacity"
            aria-valuetext={opacityText}
            onChange={(event) => heatmap.setOpacity(Number(event.target.value))}
          />
          <span className="screening-caption muted" data-testid="heatmap-opacity-readout">
            {opacityText}
          </span>
        </div>
      </Row>

      <Row label={t("heatmap.top_pct")} htmlFor={`${baseId}-top`}>
        <select
          id={`${baseId}-top`}
          className="analysis-select"
          data-testid="heatmap-top-pct"
          value={String(state.topPct)}
          onChange={(event) => heatmap.setTopPct(Number(event.target.value) as TopPct)}
        >
          {TOP_PCTS.map((pct) => (
            <option key={pct} value={String(pct)}>
              {percentOrDash(pct / 100, lang, 0)}
            </option>
          ))}
        </select>
      </Row>

      <Row label={t("heatmap.outlines")} htmlFor={`${baseId}-outlines`}>
        <input
          id={`${baseId}-outlines`}
          type="checkbox"
          className="heatmap-checkbox"
          data-testid="heatmap-outlines"
          checked={state.showOutlines}
          onChange={(event) => heatmap.setShowOutlines(event.target.checked)}
        />
      </Row>

      <Legend summary={summary} layer={state.layer} norm={state.norm} classes={classes} t={t} />

      <p className="heatmap-stats" data-testid="heatmap-stats">
        {t("heatmap.stats", {
          n_eff: countOrDash(stats.effective_patches, lang),
          n: countOrDash(stats.n, lang),
          mass: percentOrDash(stats.top10_mass, lang),
        })}
      </p>
      {stats.near_uniform && (
        <p className="heatmap-near-uniform screening-caption" data-testid="heatmap-near-uniform">
          {t("heatmap.near_uniform")}
        </p>
      )}

      <p className="screening-caption muted heatmap-note" data-testid="heatmap-note">
        {note ?? t("screening.texts_unavailable")}
        {note !== null && isUnverified(lang, texts, noteKey) && <UnverifiedMark />}
      </p>
    </section>
  );
}
