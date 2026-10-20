import { afterEach, describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import * as api from "../../services/api";
import type { AttentionSummary, ModelCardView, ScreeningResponse } from "../../services/api";
import type { Lang } from "../../i18n/format";
import { useAboutData } from "./useAboutData";
import { useAttentionSummary } from "./useAttentionSummary";
import { useModelCard } from "./useModelCard";
import { useScreening } from "./useScreening";

const ID = "inf_0123456789abcdef";

function screening(lang: Lang): ScreeningResponse {
  return { schema_version: "screening/1", inference_id: ID, language: lang } as ScreeningResponse;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useScreening", () => {
  it("never fetches without a valid inference id", () => {
    const spy = vi.spyOn(api, "fetchScreening");
    for (const id of [null, undefined, "", "inf_short", "../x", "inf_0123456789ABCDEF"]) {
      const { result } = renderHook(() => useScreening(id, "en"));
      expect(result.current).toEqual({ screening: null, error: null, loading: false });
    }
    expect(spy).not.toHaveBeenCalled();
  });

  it("refetches when the language changes and never returns the previous language", async () => {
    const spy = vi.spyOn(api, "fetchScreening").mockImplementation((_id, lang) => Promise.resolve(screening(lang)));
    const { result, rerender } = renderHook(({ lang }: { lang: Lang }) => useScreening(ID, lang), {
      initialProps: { lang: "en" as Lang },
    });
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.screening?.language).toBe("en"));

    rerender({ lang: "vi" });
    // The en payload is not handed out under vi while the vi request is in flight.
    expect(result.current.screening).toBeNull();
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.screening?.language).toBe("vi"));
    expect(spy).toHaveBeenCalledTimes(2);
    expect(spy).toHaveBeenLastCalledWith(ID, "vi");
  });

  it("drops a response that arrives after the language changed (cancelled flag)", async () => {
    let resolveEn: (value: ScreeningResponse) => void = () => undefined;
    vi.spyOn(api, "fetchScreening").mockImplementation((_id, lang) =>
      lang === "en" ? new Promise((resolve) => (resolveEn = resolve)) : Promise.resolve(screening("vi")),
    );
    const { result, rerender } = renderHook(({ lang }: { lang: Lang }) => useScreening(ID, lang), {
      initialProps: { lang: "en" as Lang },
    });
    rerender({ lang: "vi" });
    await waitFor(() => expect(result.current.screening?.language).toBe("vi"));
    resolveEn(screening("en"));
    await Promise.resolve();
    expect(result.current.screening?.language).toBe("vi");
  });

  it("exposes a failed request as an error and no screening", async () => {
    vi.spyOn(api, "fetchScreening").mockRejectedValue(new api.ApiError("stale", "stale_inference", 409));
    const { result } = renderHook(() => useScreening(ID, "en"));
    await waitFor(() => expect(result.current.error).toBeInstanceOf(api.ApiError));
    expect(result.current.screening).toBeNull();
    expect(result.current.loading).toBe(false);
  });
});

describe("useModelCard, useAttentionSummary and useAboutData", () => {
  it("fetch only for valid keys", () => {
    const card = vi.spyOn(api, "fetchModelCard");
    const summary = vi.spyOn(api, "fetchAttentionSummary");
    renderHook(() => useModelCard(null));
    renderHook(() => useModelCard(""));
    renderHook(() => useAttentionSummary(null));
    renderHook(() => useAttentionSummary("not-an-id"));
    expect(card).not.toHaveBeenCalled();
    expect(summary).not.toHaveBeenCalled();
  });

  it("load their resource once and expose it as data", async () => {
    const card = vi.spyOn(api, "fetchModelCard").mockResolvedValue({ model_id: "model_v0" } as ModelCardView);
    const summary = vi
      .spyOn(api, "fetchAttentionSummary")
      .mockResolvedValue({ inference_id: ID } as AttentionSummary);
    const about = vi
      .spyOn(api, "fetchAboutData")
      .mockResolvedValue({ schema_version: "about-data/1", acknowledgement: "a", gdc_citation: "c" });
    const cardHook = renderHook(() => useModelCard("model_v0"));
    const summaryHook = renderHook(() => useAttentionSummary(ID));
    const aboutHook = renderHook(() => useAboutData());
    await waitFor(() => expect(cardHook.result.current.data?.model_id).toBe("model_v0"));
    await waitFor(() => expect(summaryHook.result.current.data?.inference_id).toBe(ID));
    await waitFor(() => expect(aboutHook.result.current.data?.acknowledgement).toBe("a"));
    expect(card).toHaveBeenCalledTimes(1);
    expect(summary).toHaveBeenCalledTimes(1);
    expect(about).toHaveBeenCalledTimes(1);
  });

  it("report a failure as error, not as data", async () => {
    vi.spyOn(api, "fetchModelCard").mockRejectedValue(new api.ApiError("none", "model_card_not_found", 404));
    const { result } = renderHook(() => useModelCard("model_v0"));
    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(result.current.data).toBeNull();
  });
});
