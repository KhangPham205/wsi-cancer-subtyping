import { useEffect, useState, type ReactNode } from "react";
import type { ScreeningResponse } from "../../services/api";
import { useLang } from "../../i18n";
import { AboutLicences } from "./AboutLicences";
import { AssistantStatusPanel } from "./AssistantStatusPanel";
import { InsightPanel } from "./InsightPanel";
import { QAChat } from "./QAChat";
import { ReportPanel } from "./ReportPanel";
import { useAssistantStatus } from "./useAssistantStatus";

/**
 * Assistant slot composition (Phase 15, D-11): status, insight, follow-up
 * chat, report, licences — mounted as Phase 10's `assistantSlot` inside
 * `screening-assistant-slot` after the ModelCard. It owns one
 * `useAssistantStatus` (5 s poll while visible) passed to the status panel,
 * and the per-`inference_id` 409 flags (reset on selection change) that
 * feed the D-31 availability matrix.
 *
 * `qaSlot`/`reportSlot` mount the 15-03 report panel override; the 15-02
 * chat renders by default between InsightPanel and ReportPanel, and the
 * 15-03 report panel will take the reportSlot position.
 */
export interface AssistantSectionProps {
  inferenceId: string | null;
  slideId: string | null;
  screening: ScreeningResponse | null;
  modelAvailable: boolean;
  qaSlot?: ReactNode;
  reportSlot?: ReactNode;
}

export function AssistantSection({
  inferenceId,
  slideId,
  screening,
  modelAvailable,
  qaSlot = null,
  reportSlot = null,
}: AssistantSectionProps) {
  const [lang] = useLang();
  const { status, error } = useAssistantStatus(lang);
  const [flags, setFlags] = useState({ inferenceId, stale: false, pipeline: false });

  useEffect(() => {
    setFlags({ inferenceId, stale: false, pipeline: false });
  }, [inferenceId]);

  return (
    <div className="assistant-section" data-testid="assistant-section" data-slide-id={slideId ?? ""}>
      <AssistantStatusPanel status={status} statusError={error !== null} />
      <InsightPanel
        inferenceId={inferenceId}
        screening={screening}
        modelAvailable={modelAvailable}
        status={status}
        statusError={error !== null}
        pipelineStale={flags.inferenceId === inferenceId && flags.pipeline}
        inferenceStale={flags.inferenceId === inferenceId && flags.stale}
        onPipelineConflict={() => setFlags((prev) => ({ ...prev, pipeline: true }))}
        onStaleConflict={() => setFlags((prev) => ({ ...prev, stale: true }))}
      />
      {qaSlot ?? (
        <QAChat
          inferenceId={inferenceId}
          screening={screening}
          modelAvailable={modelAvailable}
          status={status}
          statusError={error !== null}
          pipelineStale={flags.inferenceId === inferenceId && flags.pipeline}
          inferenceStale={flags.inferenceId === inferenceId && flags.stale}
          onPipelineConflict={() => setFlags((prev) => ({ ...prev, pipeline: true }))}
          onStaleConflict={() => setFlags((prev) => ({ ...prev, stale: true }))}
        />
      )}
      {reportSlot ?? (
        <ReportPanel
          inferenceId={inferenceId}
          screening={screening}
          modelAvailable={modelAvailable}
          status={status}
          statusError={error !== null}
          pipelineStale={flags.inferenceId === inferenceId && flags.pipeline}
          inferenceStale={flags.inferenceId === inferenceId && flags.stale}
          onPipelineConflict={() => setFlags((prev) => ({ ...prev, pipeline: true }))}
          onStaleConflict={() => setFlags((prev) => ({ ...prev, stale: true }))}
        />
      )}
      <AboutLicences />
    </div>
  );
}
