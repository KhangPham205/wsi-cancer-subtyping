import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { MessageKey } from "../../i18n";
import { ApiError } from "../../services/api";
import type { SlideSummary } from "../../services/api";
import { checkUpload, uploadSlide } from "../../services/uploadApi";

export type UploadState =
  | { phase: "idle" }
  | { phase: "sending"; name: string; sent: number; total: number }
  | { phase: "done"; slide: SlideSummary }
  | { phase: "failed"; name: string; error: MessageKey };

interface UploadContextValue {
  state: UploadState;
  start: (file: File) => void;
  cancel: () => void;
  dismiss: () => void;
}

const ERROR_KEYS: Record<string, MessageKey> = {
  slide_unsupported: "upload.error.unsupported",
  slide_corrupted: "upload.error.damaged",
  slide_exists: "upload.error.exists",
  upload_too_large: "upload.error.too_large",
  insufficient_storage: "upload.error.disk_full",
  invalid_upload_name: "upload.error.name",
  upload_incomplete: "upload.error.incomplete",
};

const UploadContext = createContext<UploadContextValue>({
  state: { phase: "idle" },
  start: () => undefined,
  cancel: () => undefined,
  dismiss: () => undefined,
});

export function useUpload(): UploadContextValue {
  return useContext(UploadContext);
}

/** One upload at a time, held above the pages so it continues while the user looks at another slide. */
export function UploadProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<UploadState>({ phase: "idle" });
  const running = useRef<AbortController | null>(null);

  const start = useCallback((file: File) => {
    if (running.current !== null) return;
    const controller = new AbortController();
    running.current = controller;
    const finish = (next: UploadState) => {
      if (running.current !== controller) return;
      running.current = null;
      setState(next);
    };
    setState({ phase: "sending", name: file.name, sent: 0, total: file.size });
    checkUpload(file)
      .then(() => {
        controller.signal.throwIfAborted();
        return uploadSlide(file, controller.signal, (sent) => {
          if (running.current === controller) {
            setState({ phase: "sending", name: file.name, sent: Math.min(sent, file.size), total: file.size });
          }
        });
      })
      .then((slide) => finish({ phase: "done", slide }))
      .catch((e: unknown) =>
        finish({
          phase: "failed",
          name: file.name,
          error: (e instanceof ApiError && ERROR_KEYS[e.code]) || "upload.error.connection",
        }),
      );
  }, []);

  const cancel = useCallback(() => {
    const controller = running.current;
    running.current = null;
    controller?.abort();
    setState({ phase: "idle" });
  }, []);

  const dismiss = useCallback(() => {
    if (running.current === null) setState({ phase: "idle" });
  }, []);

  useEffect(() => () => running.current?.abort(), []);

  // Closing or reloading the tab would lose the transfer, so the browser asks first.
  const sending = state.phase === "sending";
  useEffect(() => {
    if (!sending) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);

  const value = useMemo(() => ({ state, start, cancel, dismiss }), [state, start, cancel, dismiss]);
  return <UploadContext.Provider value={value}>{children}</UploadContext.Provider>;
}
