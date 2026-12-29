import { useRef, useState } from "react";
import type { DragEvent } from "react";
import { Link } from "react-router-dom";
import { useLang, useT } from "../../i18n";
import { slidePath } from "../../routes";
import { formatBytes } from "../slide-browser/formatBytes";
import { useUpload } from "./UploadProvider";

const ACCEPT = ".svs,.tif,.tiff";

/** Add a slide: choose a file or drop one here. */
export function UploadPanel() {
  const t = useT();
  const [lang] = useLang();
  const { state, start, cancel, dismiss } = useUpload();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const sending = state.phase === "sending";

  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files[0];
    if (file && !sending) start(file);
  };

  return (
    <section
      className={`upload${over && !sending ? " upload--over" : ""}`}
      data-testid="upload-panel"
      aria-label={t("upload.title")}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <div className="upload__row">
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          hidden
          data-testid="upload-input"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ""; // the same file can be chosen again after an error
            if (file) start(file);
          }}
        />
        <button
          type="button"
          className="processing-btn processing-btn--active"
          onClick={() => input.current?.click()}
          disabled={sending}
        >
          {t("upload.choose")}
        </button>
        <p className="muted">{t("upload.hint")}</p>
      </div>

      {state.phase === "sending" && (
        <div className="upload__status" data-testid="upload-sending">
          <span className="upload__name">{state.name}</span>
          <progress value={state.sent} max={state.total} aria-label={t("upload.progress_aria", { name: state.name })} />
          <span className="muted">
            {state.sent >= state.total
              ? t("upload.checking")
              : t("upload.progress", { sent: formatBytes(state.sent, lang), total: formatBytes(state.total, lang) })}
          </span>
          <button type="button" className="processing-btn" onClick={cancel}>
            {t("upload.cancel")}
          </button>
        </div>
      )}
      <div role="status">
        {state.phase === "done" && (
          <div className="upload__status" data-testid="upload-done">
            <span>{t("upload.done", { name: state.slide.display_name })}</span>
            <Link to={slidePath(state.slide.slide_id)} onClick={dismiss}>
              {t("upload.open")}
            </Link>
          </div>
        )}
      </div>
      {state.phase === "failed" && (
        <div className="upload__status" role="alert" data-testid="upload-failed">
          <span className="error">
            {t("upload.failed", { name: state.name })} {t(state.error)}
          </span>
          <button type="button" className="processing-btn" onClick={dismiss}>
            {t("upload.dismiss")}
          </button>
        </div>
      )}
    </section>
  );
}
