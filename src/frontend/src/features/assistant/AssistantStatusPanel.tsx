/**
 * Minimal assistant status panel (Phase 14, D-39 + UI-SPEC contract).
 *
 * Mounted in the Screening tab through its `assistantSlot`. Polls
 * `getAssistantStatus` every 5 s only while mounted and while the document is
 * visible; the timer is cleaned up on unmount and a language change
 * re-fetches immediately. Backend-owned `message.text` renders verbatim with
 * `lang` plus `data-unverified`; the admin hint shows only inside `<details>`.
 * Backend 503 states render as message text, never as the fetch-failure box.
 */
import { useEffect, useState } from "react";
import { useLang, useT } from "../../i18n";
import { UnverifiedMark } from "../screening/UnverifiedMark";
import type { AssistantStatus } from "./types";
import { toStatusView } from "./statusModel";
import { getAssistantStatus } from "../../services/assistantApi";

const POLL_MS = 5000;

export function AssistantStatusPanel() {
  const [lang] = useLang();
  const t = useT();
  const [snapshot, setSnapshot] = useState<AssistantStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const next = await getAssistantStatus(lang);
        if (!cancelled) {
          setSnapshot(next);
          setFailed(false);
        }
      } catch {
        if (!cancelled) {
          setFailed(true);
        }
      }
    };
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, POLL_MS);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void load();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [lang]);

  if (snapshot === null && !failed) {
    return (
      <div className="assistant-status" data-testid="assistant-status">
        <div className="assistant-status__loading" role="status">
          <span className="screening-spinner" aria-hidden="true" />
          <span>{t("assistant.loading")}</span>
        </div>
      </div>
    );
  }

  if (snapshot === null) {
    return (
      <div className="assistant-status" data-testid="assistant-status">
        <div className="analysis-unavailable" role="alert">
          <span className="error">{t("assistant.load_error")}</span>
        </div>
      </div>
    );
  }

  const view = toStatusView(snapshot, lang);
  const message = snapshot.message;
  return (
    <div className="assistant-status" data-testid="assistant-status">
      <p
        data-testid="assistant-status-message"
        lang={snapshot.lang}
        data-unverified={message.unverified}
        className={
          view.showCautionBar
            ? "assistant-status__message assistant-status__message--caution"
            : "assistant-status__message"
        }
      >
        {message.text}
        {message.unverified ? <UnverifiedMark /> : null}
      </p>
      {view.showBusyLine && view.busyText !== null ? (
        <div className="assistant-status__busy" role="status">
          <span className="screening-spinner" aria-hidden="true" />
          <span className="assistant-status__progress">{view.busyText}</span>
        </div>
      ) : null}
      {view.showAdminHint && message.admin_hint !== null ? (
        <details className="analysis-details" data-testid="assistant-status-admin">
          <summary>{t("assistant.admin_details")}</summary>
          <div className="assistant-status__admin-body" lang="en">
            {message.admin_hint}
          </div>
        </details>
      ) : null}
    </div>
  );
}
