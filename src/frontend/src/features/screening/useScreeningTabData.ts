/**
 * Everything the Screening tab and the viewer's heatmap layer share, built once from the lifted AnalysisPanel selection (D-34).
 *
 * `App` calls this hook (the heatmap state must outlive the tab, because the heatmap stays on the slide while another tab is
 * shown) and hands the result to `ScreeningTab` and to the `WSIViewer` props. The hook fetches nothing itself and polls nothing:
 * each resource hook below is keyed by the selection's inference id, model id and the UI language.
 */

import { useLang, useSafetyTexts } from "../../i18n";
import type { ModelCardView, SafetyTextsPayload, ScreeningResponse, AttentionSummary } from "../../services/api";
import { deriveScreeningState } from "./screeningState";
import type { AnalysisSelection, ScreeningView } from "./screeningState";
import { useAttentionSummary } from "./useAttentionSummary";
import { useHeatmap } from "./useHeatmap";
import type { HeatmapController } from "./useHeatmap";
import { useModelCard } from "./useModelCard";
import { useScreening } from "./useScreening";

export interface ScreeningTabData {
  /** The one D-36 row to show; a predicted subtype, confidence or heatmap is only possible in its `ready` row. */
  view: ScreeningView;
  texts: SafetyTextsPayload | null;
  textsError: Error | null;
  screening: ScreeningResponse | null;
  screeningError: Error | null;
  card: ModelCardView | null;
  cardError: Error | null;
  summary: AttentionSummary | null;
  summaryError: Error | null;
  heatmap: HeatmapController;
}

export function useScreeningTabData(selection: AnalysisSelection): ScreeningTabData {
  const [lang] = useLang();
  const inferenceId = selection.result?.inference_id ?? null;
  const { texts, error: textsError } = useSafetyTexts(lang);
  const { screening, error: screeningError } = useScreening(inferenceId, lang);
  const { data: card, error: cardError } = useModelCard(selection.model?.model_id ?? null);
  const { data: summary, error: summaryError } = useAttentionSummary(inferenceId);
  const heatmap = useHeatmap(inferenceId, summary);

  const view = deriveScreeningState({
    selection,
    screening,
    screeningError,
    summaryError,
    card,
    cardError,
    texts,
    textsError,
  });

  return { view, texts, textsError, screening, screeningError, card, cardError, summary, summaryError, heatmap };
}
