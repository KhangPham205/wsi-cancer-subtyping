import { apiErrorFrom, jsonOrThrow, postJson } from "./api";
import type { SlideSummary } from "./api";

/** Asked before sending the file, so a refusal does not cost the transfer. */
export async function checkUpload(file: File): Promise<void> {
  await jsonOrThrow(await postJson("/api/uploads/check", { filename: file.name, size_bytes: file.size }));
}

/** XMLHttpRequest, because fetch does not report upload progress. The body is the file itself. */
export function uploadSlide(
  file: File,
  signal: AbortSignal,
  onProgress: (sentBytes: number) => void,
): Promise<SlideSummary> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/uploads");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    // In a header, not in the URL: servers log URLs, and a file name may identify a patient.
    xhr.setRequestHeader("X-Upload-Filename", encodeURIComponent(file.name));
    xhr.upload.onprogress = (e) => onProgress(e.loaded);
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* a proxy error page */
      }
      if (xhr.status === 201 && body !== null) resolve(body as SlideSummary);
      else reject(apiErrorFrom(body, xhr.status));
    };
    xhr.onerror = () => reject(new Error("network"));
    xhr.onabort = () => reject(new DOMException("aborted", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort());
    xhr.send(file);
  });
}

/** Removes an uploaded slide with everything computed from it. */
export async function deleteSlide(slideId: string): Promise<void> {
  const resp = await fetch(`/api/slides/${encodeURIComponent(slideId)}`, { method: "DELETE" });
  if (!resp.ok) await jsonOrThrow(resp);
}
