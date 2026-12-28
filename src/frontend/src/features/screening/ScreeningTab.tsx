import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Tabs } from "../../components/Tabs";
import { safetyText, useLang, useT } from "../../i18n";
import { RESULT_SECTIONS } from "../../routes";
import type { ResultSection } from "../../routes";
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
 * The results of one slide (Phase 22 step 3), in five sections: Summary, Heatmap, Assistant, Report and Model.
 *
 * - The non-diagnostic banner, and the synthetic banner of a synthetic result, stand above whichever section is open
 *   (T-10-02-02). The banner is the backend `banner` safety text; when the texts are missing it falls back to the catalogue line,
 *   so it is never absent and never empty.
 * - Overview, controls and gallery render only in the `ready` row, and every one of them carries the "association, not
 *   localisation" caption (R-19, T-10-02-01); the controls' unavailable box replaces the controls when the heatmap is unavailable.
 * - Every section stays mounted, so a running answer or report survives switching.
 * - Every string is a React text node (T-10-02-03).
 */

export interface ScreeningTabProps {
  selection: AnalysisSelection;
  data: ScreeningTabData;
  /** The gallery's "Show in viewer": the level-0 rectangle to fit the viewer to. */
  onShowInViewer: (rect: Level0Rect) => void;
  assistantSlot?: ReactNode;
  reportSlot?: ReactNode;
  /** The open section (the URL decides). Without it the component keeps its own. */
  section?: ResultSection;
  onSection?: (section: ResultSection) => void;
  onAnalyze?: () => void;
}

function isUnverified(lang: string, texts: SafetyTextsPayload | null, key: string): boolean {
  return lang === "vi" && (texts?.unverified_keys ?? []).includes(key);
}

export function ScreeningTab({
  selection,
  data,
  onShowInViewer,
  assistantSlot,
  reportSlot,
  section,
  onSection,
  onAnalyze,
}: ScreeningTabProps) {
  const t = useT();
  const [lang] = useLang();
  const { view, texts, textsError, screening, screeningError, card, cardError, summary, heatmap } = data;
  const rootRef = useRef<HTMLDivElement>(null);
  const [ownSection, setOwnSection] = useState<ResultSection>("summary");
  const active = section ?? ownSection;
  const select = (next: ResultSection) => {
    setOwnSection(next);
    onSection?.(next);
  };
  /** A button inside a section opens another one: its tab takes the focus, because the button itself is now hidden. */
  const jumpTo = (next: ResultSection) => {
    select(next);
    rootRef.current?.querySelector<HTMLElement>(`[data-testid="results-tab-${next}"]`)?.focus({ preventScroll: true });
  };
  useEffect(() => {
    const column = rootRef.current?.closest(".app__right");
    if (column) column.scrollTop = 0;
  }, [active]);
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

  const banners = (
    <>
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
    </>
  );

  const panels: Record<ResultSection, ReactNode> = {
    summary: (
      <ScreeningOutput
        view={view}
        selection={selection}
        screening={screening}
        card={card}
        texts={texts}
        screeningError={screeningError}
        cardError={cardError}
        onSection={jumpTo}
        onAnalyze={onAnalyze}
      />
    ),
    heatmap:
      ready && inferenceId !== null ? (
        <>
          <OverviewThumbs
            inferenceId={inferenceId}
            heatmapAvailable={view.heatmap !== "unavailable"}
            params={{ layer: heatmap.state.layer, norm: heatmap.state.norm, topPct: heatmap.state.topPct }}
            texts={texts}
          />
          <HeatmapControls summary={summary} heatmap={heatmap} unavailableReason={unavailableReason} texts={texts} />
          {summary !== null && unavailableReason === null && (
            <TopPatchGallery summary={summary} inferenceId={inferenceId} onShowInViewer={showInViewer} texts={texts} />
          )}
        </>
      ) : (
        <div className="screening-state" data-testid="heatmap-no-result">
          <p>{t("results.heatmap_none")}</p>
          <button type="button" className="link-btn" onClick={() => jumpTo("summary")}>
            {t("results.open_summary")}
          </button>
        </div>
      ),
    assistant:
      assistantSlot !== undefined && assistantSlot !== null ? (
        <div data-testid="screening-assistant-slot">{assistantSlot}</div>
      ) : null,
    report: reportSlot ?? null,
    model: (
      <>
        <ModelCard card={card} status={view.cardStatus} errorDetail={cardError} texts={texts} defaultOpen />
        <AboutData />
      </>
    ),
  };

  return (
    <div ref={rootRef} className="screening-panel" data-testid="screening-tab">
      <Tabs
        variant="compact"
        testIdPrefix="results"
        ariaLabel={t("results.sections")}
        defaultId="summary"
        activeId={active}
        onSelect={(id) => select(id as ResultSection)}
        notice={banners}
        tabs={RESULT_SECTIONS.map((id) => ({ id, label: t(`results.section.${id}`), panel: panels[id] }))}
      />
    </div>
  );
}
