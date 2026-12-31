import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fetchSlides, type SlideSummary } from "../../services/api";
import { RUNNING_POLL_MS, useSlides } from "./useSlides";

vi.mock("../../services/api", async (original) => ({
  ...(await original<typeof import("../../services/api")>()),
  fetchSlides: vi.fn(),
}));

const list = (analysis_state: SlideSummary["analysis_state"]): SlideSummary[] => [
  { slide_id: "slide_1", display_name: "a", file_size_bytes: 1, status: "ready", analysis_state },
];
const fetchMock = vi.mocked(fetchSlides);
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  fetchMock.mockReset();
});

it("checks again while a slide is running, survives a failed check, and stops when it is done", async () => {
  fetchMock
    .mockResolvedValueOnce(list("running"))
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(list("ready"));
  const { result } = renderHook(() => useSlides());
  await pass(0);
  expect(result.current.slides[0].analysis_state).toBe("running");
  await pass(RUNNING_POLL_MS);
  expect(result.current.error).toBeNull();
  expect(result.current.slides).toHaveLength(1);
  await pass(RUNNING_POLL_MS);
  expect(result.current.slides[0].analysis_state).toBe("ready");
  await pass(RUNNING_POLL_MS * 4);
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

it("reports a failed first load and recovers on refresh", async () => {
  fetchMock.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(list("not_analysed"));
  const { result } = renderHook(() => useSlides());
  await pass(0);
  expect(result.current.error).toBe("");
  act(() => result.current.refresh());
  await pass(0);
  expect(result.current.error).toBeNull();
  expect(result.current.slides).toHaveLength(1);
});
