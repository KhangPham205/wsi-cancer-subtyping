import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { ScreeningResponse } from "../../services/api";
import { useLang } from "../../i18n";
import { AboutLicences } from "./AboutLicences";
import { AssistantStatusPanel } from "./AssistantStatusPanel";
import { InsightPanel } from "./InsightPanel";
import { QAChat } from "./QAChat";
import { ReportPanel, type ReportPanelProps } from "./ReportPanel";
import { useAssistantStatus } from "./useAssistantStatus";

/**
 * Assistant composition (Phase 15 D-11, split in two sections by Phase 22 step 3): `AssistantSection` holds status, insight,
 * follow-up chat and licences, `ReportSection` the PDF report.
 *
 * `AssistantProvider` stands above both. It owns the one `useAssistantStatus` (5 s poll while visible) and the
 * per-`inference_id` 409 flags (reset on selection change) that feed the D-31 availability matrix, so a stale result found by
 * one section disables the actions of the other too.
 */
export interface AssistantProviderProps {
  inferenceId: string | null;
  slideId: string | null;
  screening: ScreeningResponse | null;
  modelAvailable: boolean;
  children: ReactNode;
}

type Shared = Omit<ReportPanelProps, "visible"> & { slideId: string | null };

const AssistantContext = createContext<Shared | null>(null);

function useShared(): Shared {
  const shared = useContext(AssistantContext);
  if (shared === null) throw new Error("AssistantProvider is missing");
  return shared;
}

export function AssistantProvider({ inferenceId, slideId, screening, modelAvailable, children }: AssistantProviderProps) {
  const [lang] = useLang();
  const { status, error } = useAssistantStatus(lang);
  const [flags, setFlags] = useState({ inferenceId, stale: false, pipeline: false });

  useEffect(() => {
    setFlags({ inferenceId, stale: false, pipeline: false });
  }, [inferenceId]);

  const shared = useMemo<Shared>(
    () => ({
      inferenceId,
      slideId,
      screening,
      modelAvailable,
      status,
      statusError: error !== null,
      pipelineStale: flags.inferenceId === inferenceId && flags.pipeline,
      inferenceStale: flags.inferenceId === inferenceId && flags.stale,
      onPipelineConflict: () => setFlags((prev) => ({ ...prev, pipeline: true })),
      onStaleConflict: () => setFlags((prev) => ({ ...prev, stale: true })),
    }),
    [inferenceId, slideId, screening, modelAvailable, status, error, flags],
  );
  return <AssistantContext.Provider value={shared}>{children}</AssistantContext.Provider>;
}

export function AssistantSection() {
  const { slideId, ...panel } = useShared();
  return (
    <div className="assistant-section" data-testid="assistant-section" data-slide-id={slideId ?? ""}>
      <AssistantStatusPanel status={panel.status} statusError={panel.statusError} />
      <InsightPanel {...panel} />
      <QAChat {...panel} />
      <AboutLicences />
    </div>
  );
}

/** `visible`: the section is open. Opening it reads the answered questions again, so one just asked can go into the report. */
export function ReportSection({ visible }: { visible: boolean }) {
  const { slideId, ...panel } = useShared();
  return (
    <div className="assistant-section" data-testid="report-section" data-slide-id={slideId ?? ""}>
      <ReportPanel {...panel} visible={visible} />
    </div>
  );
}
