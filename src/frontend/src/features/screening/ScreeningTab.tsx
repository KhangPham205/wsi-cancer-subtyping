import type { ReactNode } from "react";
import { safetyText, useLang, useT } from "../../i18n";
import type { SafetyTextsPayload } from "../../services/api";
import type { Level0Rect } from "../wsi-viewer/heatmapLayer";
import { AboutData } from "./AboutData";
import { HeatmapControls } from "./HeatmapControls";
import { ModelCard } from "./ModelCard";
import { OverviewThumbs } from "./OverviewThumbs";
import { ScreeningOutput } from "./ScreeningOutput";
import type { AnalysisSelection } from "./screeningState";
import { TopPatchGallery } from "./TopPatchGallery";
import { UnverifiedMark } from "./UnverifiedMark";
import type { ScreeningTabData } from "./useScreeningTabData";

/**
 * The composed Screening tab (D-35), top to bottom: the persistent non-diagnostic banner, the synthetic banner (synthetic results
 * only), the output card, the overview pair, the heatmap controls, the top-patch gallery, the model card, About data and, only
 * when given, the assistant slot.
 *
 * - The banner and About data render in every D-36 row (T-10-02-02). The banner is the backend `banner` safety text; when the
 *   texts are missing it falls back to the catalogue line, so the banner is never absent and never empty.
 * - Overview, controls and gallery render only in the `ready` row, and every one of them carries the "association, not
 *   localisation" caption (R-19, T-10-02-01); the controls' unavailable box replaces the controls when the heatmap is unavailable.
 * - The tab renders the same output with and without `assistantSlot` (Phases 14-15 mount into it, D-35 item 9).
 * - Every string is a React text node (T-10-02-03).
 */

export interface ScreeningTabProps {
  selection: AnalysisSelection;
  data: ScreeningTabData;
  /** The gallery's "Show in viewer": the level-0 rectangle to fit the viewer to. */
  onShowInViewer: (rect: Level0Rect) => void;
  assistantSlot?: ReactNode;
}

function isUnverified(lang: string, texts: SafetyTextsPayload | null, key: string): boolean {
  return lang === "vi" && (texts?.unverified_keys ?? []).includes(key);
}

export function ScreeningTab({ selection, data, onShowInViewer, assistantSlot }: ScreeningTabProps) {
  const t = useT();
  const [lang] = useLang();
  const { view, texts, textsError, screening, screeningError, card, cardError, summary, heatmap } = data;
  const ready = view.state === "ready" && screening !== null;
  const inferenceId = selection.result?.inference_id ?? null;

  const banner = safetyText(texts, "banner");
  // Pending texts say "loading", failed or incomplete texts say so; neither leaves the banner empty.
  const bannerText = banner ?? (texts === null && textsError === null ? t("screening.loading") : t("screening.texts_unavailable"));
  const syntheticText =
    safetyText(texts, "synthetic_watermark") ?? t("screening.honesty_meaning.synthetic");

  const showInViewer = (rect: Level0Rect) => {
    // Outline the matching most-attended patch when the tile is one of them; other tiles only move the viewer.
    const match = summary?.top_k.find(
      (p) => p.x_level0 === rect.x && p.y_level0 === rect.y && p.width_level0 === rect.width && p.height_level0 === rect.height,
    );
    heatmap.setFocused(match ? match.rank : null);
    onShowInViewer(rect);
  };

  const unavailableReason = view.heatmap === "unavailable" ? (view.heatmapReason ?? "attention_unavailable") : null;

  return (
    <div className="processing-panel screening-panel" data-testid="screening-tab">
      <div className="screening-banner" role="note" data-testid="screening-banner">
        {bannerText}
        {banner !== null && isUnverified(lang, texts, "banner") && <UnverifiedMark />}
      </div>

      {view.synthetic && (
        <div className="screening-synthetic-banner" data-testid="screening-synthetic-banner">
          {syntheticText}
          {isUnverified(lang, texts, "synthetic_watermark") && <UnverifiedMark />}
        </div>
      )}

      <ScreeningOutput
        view={view}
        selection={selection}
        screening={screening}
        card={card}
        texts={texts}
        screeningError={screeningError}
        cardError={cardError}
      />

      {ready && inferenceId !== null && (
        <OverviewThumbs
          inferenceId={inferenceId}
          heatmapAvailable={view.heatmap !== "unavailable"}
          params={{ layer: heatmap.state.layer, norm: heatmap.state.norm, topPct: heatmap.state.topPct }}
          texts={texts}
        />
      )}

      {ready && (
        <HeatmapControls summary={summary} heatmap={heatmap} unavailableReason={unavailableReason} texts={texts} />
      )}

      {ready && inferenceId !== null && summary !== null && unavailableReason === null && (
        <TopPatchGallery summary={summary} inferenceId={inferenceId} onShowInViewer={showInViewer} texts={texts} />
      )}

      <ModelCard card={card} status={view.cardStatus} errorDetail={cardError} texts={texts} />

      <AboutData />

      {assistantSlot !== undefined && assistantSlot !== null && (
        <div className="screening-assistant-slot" data-testid="screening-assistant-slot">
          {assistantSlot}
        </div>
      )}
    </div>
  );
}
