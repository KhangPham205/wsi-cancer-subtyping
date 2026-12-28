import { useEffect, useRef, useState } from "react";
import type { ScreeningResponse } from "../../services/api";
import { ApiError } from "../../services/api";
import { formatDateTime, useLang, useT, type MessageKey } from "../../i18n";
import { formatBytes } from "../slide-browser/SlideBrowser";
import {
  createReport,
  deleteReport,
  getConversation,
  getReport,
  listReports,
} from "../../services/assistantApi";
import type { AssistantStatus, QATurnResponse, ReportInfo } from "./types";
import { assistantAvailability, type AvailabilityReason } from "./availability";
import { usePoll } from "./usePoll";

const REASON_KEYS = {
  model_unavailable: "assistant.reason.model_unavailable",
  no_inference: "assistant.reason.no_inference",
  inference_stale: "assistant.reason.inference_stale",
  synthetic_refused: "assistant.reason.synthetic_refused",
  inference_pipeline_stale: "assistant.reason.inference_pipeline_stale",
  assistant_disabled: "assistant.reason.assistant_disabled",
  llm_unavailable: "assistant.reason.llm_unavailable",
  llm_unsupported_version: "assistant.reason.llm_unsupported_version",
  llm_model_missing: "assistant.reason.llm_model_missing",
  llm_digest_mismatch: "assistant.reason.llm_digest_mismatch",
  index_unavailable: "assistant.reason.index_unavailable",
  index_incompatible: "assistant.reason.index_incompatible",
  status_unknown: "assistant.reason.status_unknown",
  path_config: "assistant.reason.path_config",
} as const;

const REPORT_STAGE_KEYS: Record<string, MessageKey> = {
  loading_snapshot: "report.ui.stage.loading_snapshot",
  rendering_images: "report.ui.stage.rendering_images",
  rendering_pdf: "report.ui.stage.rendering_pdf",
  verifying: "report.ui.stage.verifying",
  publishing: "report.ui.stage.publishing",
};

const REPORT_STATUS_KEYS: Record<string, MessageKey> = {
  queued: "report.ui.status.queued",
  running: "report.ui.status.running",
  completed: "report.ui.status.completed",
  failed: "report.ui.status.failed",
};

export interface ReportPanelProps {
  inferenceId: string | null;
  screening: ScreeningResponse | null;
  modelAvailable: boolean;
  status: AssistantStatus | null;
  statusError: boolean;
  pipelineStale: boolean;
  inferenceStale: boolean;
  onPipelineConflict: () => void;
  onStaleConflict: () => void;
  visible?: boolean;
}

function isTerminal(info: ReportInfo): boolean {
  return info.status === "completed" || info.status === "failed";
}

export function ReportPanel(props: ReportPanelProps) {
  const { inferenceId, visible = true } = props;
  const t = useT();
  const [uiLang] = useLang();
  const [reportLang, setReportLang] = useState<"en" | "vi">(uiLang);
  const [turns, setTurns] = useState<QATurnResponse[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [creating, setCreating] = useState<ReportInfo | null>(null);
  const [createError, setCreateError] = useState<ApiError | null>(null);
  const [history, setHistory] = useState<ReportInfo[]>([]);
  const [deleteArmed, setDeleteArmed] = useState<string | null>(null);

  useEffect(() => {
    setReportLang(uiLang);
  }, [uiLang]);

  useEffect(() => {
    setCreating(null);
    setCreateError(null);
    setDeleteArmed(null);
    if (inferenceId === null) {
      setTurns([]);
      setHistory([]);
      setSelected(new Set());
      return;
    }
    let cancelled = false;
    void listReports(inferenceId, reportLang).then(
      (rows) => {
        if (!cancelled) setHistory(rows);
      },
      () => {
        if (!cancelled) setHistory([]);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [inferenceId, reportLang]);

  // Read again each time the section opens. Turns already listed keep the user's choice; new ones start selected.
  const listed = useRef<{ key: string; ids: Set<string> }>({ key: "", ids: new Set() });
  useEffect(() => {
    if (inferenceId === null || !visible) return;
    const key = `${inferenceId}/${reportLang}`;
    let cancelled = false;
    void getConversation(inferenceId, reportLang).then(
      (conv) => {
        if (cancelled) return;
        const completed = conv.turns.filter((turn) => turn.status === "completed");
        const known = listed.current.key === key ? listed.current.ids : new Set<string>();
        listed.current = { key, ids: new Set(completed.map((turn) => turn.qa_id)) };
        setTurns(completed);
        setSelected(
          (prev) => new Set(completed.map((turn) => turn.qa_id).filter((id) => !known.has(id) || prev.has(id))),
        );
      },
      () => {
        if (!cancelled) {
          listed.current = { key: "", ids: new Set() };
          setTurns([]);
          setSelected(new Set());
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [inferenceId, reportLang, visible]);

  useEffect(() => {
    if (createError !== null && createError.code === "inference_pipeline_stale") {
      props.onPipelineConflict();
    } else if (
      createError !== null &&
      (createError.code === "stale_inference" || createError.code === "inference_not_found")
    ) {
      props.onStaleConflict();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [createError]);

  usePoll(
    async () => {
      if (creating === null) return "stop";
      try {
        const next = await getReport(creating.report_id);
        setCreating(next);
        setHistory((prev) => {
          const rest = prev.filter((entry) => entry.report_id !== next.report_id);
          return [next, ...rest];
        });
        return isTerminal(next) ? "stop" : "continue";
      } catch {
        return "continue";
      }
    },
    { active: creating !== null && !isTerminal(creating) },
  );

  const availability = assistantAvailability({
    inferenceId,
    screening: props.screening,
    modelAvailable: props.modelAvailable,
    status: props.status,
    statusError: props.statusError,
    inferenceStale: props.inferenceStale,
    pipelineStale: props.pipelineStale,
  });
  // XR-07: an observed 409 for this inference disables creation (history
  // stays readable and deletable); report is disabled only by reasons 1-5.
  const reportReason: AvailabilityReason | null = props.pipelineStale
    ? "inference_pipeline_stale"
    : availability.report;
  const busy = creating !== null && !isTerminal(creating);

  const handleCreate = async () => {
    if (inferenceId === null) return;
    setCreateError(null);
    const allChecked = turns.length > 0 && turns.every((turn) => selected.has(turn.qa_id));
    try {
      const info = await createReport(inferenceId, {
        language: reportLang,
        qa_ids: turns.length === 0 || allChecked ? null : [...selected],
      });
      setCreating(info);
      setHistory((prev) => {
        const rest = prev.filter((entry) => entry.report_id !== info.report_id);
        return [info, ...rest];
      });
    } catch (error) {
      setCreating(null);
      setCreateError(error instanceof ApiError ? error : new ApiError("Report failed.", "unknown", 0));
    }
  };

  const handleDelete = async (reportId: string) => {
    if (deleteArmed !== reportId) {
      setDeleteArmed(reportId);
      return;
    }
    setDeleteArmed(null);
    try {
      await deleteReport(reportId);
      setHistory((prev) => prev.filter((entry) => entry.report_id !== reportId));
      setCreating((prev) => (prev !== null && prev.report_id === reportId ? null : prev));
    } catch (error) {
      setCreateError(error instanceof ApiError ? error : new ApiError("Delete failed.", "unknown", 0));
    }
  };

  const stageLabel = (info: ReportInfo): string => {
    if (info.status === "completed") return t("report.ui.status.completed");
    if (info.status === "failed") return t("report.ui.status.failed");
    const key = info.stage !== null ? REPORT_STAGE_KEYS[info.stage] : undefined;
    return key === undefined ? (info.stage ?? info.status) : t(key);
  };

  return (
    <section className="report-panel" data-testid="report-panel" aria-label={t("report.ui.heading")}>
      <h3 className="report-panel__title">{t("report.ui.heading")}</h3>
      {reportReason !== null ? (
        <p className="analysis-unavailable" data-testid="assistant-disabled-reason">
          {t(REASON_KEYS[reportReason])}
        </p>
      ) : null}
      <label className="report-panel__language">
        {t("report.ui.language")}
        <select
          className="analysis-select"
          data-testid="report-language"
          value={reportLang}
          onChange={(event) => setReportLang(event.target.value as "en" | "vi")}
        >
          <option value="en">English</option>
          <option value="vi">Tiếng Việt</option>
        </select>
      </label>
      {turns.length > 0 ? (
        <fieldset className="report-panel__qa">
          <legend>{t("report.ui.include_heading")}</legend>
          {turns.map((turn) => (
            <label key={turn.qa_id} className="report-panel__qa-row">
              <input
                type="checkbox"
                data-testid={`report-qa-${turn.qa_id}`}
                checked={selected.has(turn.qa_id)}
                onChange={() =>
                  setSelected((prev) => {
                    const next = new Set(prev);
                    if (next.has(turn.qa_id)) next.delete(turn.qa_id);
                    else next.add(turn.qa_id);
                    return next;
                  })
                }
              />
              <span>{turn.question}</span>
            </label>
          ))}
        </fieldset>
      ) : null}
      <button
        type="button"
        className="processing-btn processing-btn--active"
        data-testid="report-create"
        disabled={reportReason !== null || busy || inferenceId === null}
        onClick={() => void handleCreate()}
      >
        {t("report.ui.create")}
      </button>
      {busy && creating !== null ? (
        <p className="muted" role="status" aria-live="polite" data-testid="report-stage">
          {stageLabel(creating)}
        </p>
      ) : null}
      {createError !== null ? (
        <p className="error" role="alert" data-testid="report-error">
          [{createError.code ?? "unknown"}] {createError.message}
        </p>
      ) : null}
      {creating !== null && creating.status === "completed" && creating.download_url !== null ? (
        <a
          href={creating.download_url}
          download
          className="report-panel__download"
          data-testid="report-download"
        >
          {t("report.ui.download")}
        </a>
      ) : null}
      <div className="report-panel__history" data-testid="report-history">
        <h4>{t("report.ui.history_heading")}</h4>
        {history.length === 0 ? (
          <p className="muted">{t("report.ui.empty_history")}</p>
        ) : (
          <ul>
            {history.map((entry) => (
              <li key={entry.report_id} data-testid={`report-history-${entry.report_id}`}>
                <span className="report-panel__facts">
                  {[
                    formatDateTime(entry.created_at ?? "", uiLang),
                    entry.language === "vi" ? "Tiếng Việt" : "English",
                    entry.pages !== null ? t("report.ui.pages", { count: entry.pages }) : null,
                    entry.pdf_bytes !== null ? formatBytes(entry.pdf_bytes, uiLang) : null,
                    entry.status === "completed" ? null : t(REPORT_STATUS_KEYS[entry.status] ?? "report.ui.status.queued"),
                    // A report from a synthetic or undocumented model says so.
                    entry.honesty_level === "TRAINED-ON-REAL" ? null : entry.honesty_level,
                  ]
                    .filter((part) => part !== null && part !== "")
                    .join(" · ")}
                </span>
                {entry.status === "completed" && entry.download_url !== null ? (
                  <a
                    href={entry.download_url}
                    download
                    className="report-panel__download"
                    data-testid={`report-download-${entry.report_id}`}
                  >
                    {t("report.ui.download")}
                  </a>
                ) : null}
                {deleteArmed === entry.report_id ? (
                  <>
                  <button
                    type="button"
                    className="processing-btn"
                    data-testid={`report-delete-confirm-${entry.report_id}`}
                    onClick={() => void handleDelete(entry.report_id)}
                  >
                    {t("report.ui.delete_confirm")}
                  </button>
                    <button type="button" className="processing-btn" onClick={() => setDeleteArmed(null)}>
                      {t("report.ui.delete_cancel")}
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="processing-btn"
                    data-testid={`report-delete-${entry.report_id}`}
                    onClick={() => void handleDelete(entry.report_id)}
                  >
                    {t("report.ui.delete")}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
