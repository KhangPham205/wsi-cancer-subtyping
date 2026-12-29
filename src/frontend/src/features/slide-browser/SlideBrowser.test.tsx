import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render as rtlRender, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { SlideBrowser } from "./SlideBrowser";

const render = (node: ReactElement) => rtlRender(<MemoryRouter>{node}</MemoryRouter>);

const baseProps = {
  loading: false,
  error: null as string | null,
  onRefresh: vi.fn(),
};

describe("SlideBrowser", () => {
  it("shows the empty state when there are no slides", () => {
    render(<SlideBrowser {...baseProps} slides={[]} />);
    expect(screen.getByTestId("slides-empty")).toBeInTheDocument();
  });

  it("shows the loading state", () => {
    render(<SlideBrowser {...baseProps} loading slides={[]} />);
    expect(screen.getByTestId("slides-loading")).toBeInTheDocument();
  });

  it("shows the error state", () => {
    render(<SlideBrowser {...baseProps} error="boom" slides={[]} />);
    expect(screen.getByTestId("slides-error")).toHaveTextContent("boom");
  });

  it("renders each readable slide as a link to its page", () => {
    render(
      <SlideBrowser
        {...baseProps}
        slides={[
          { slide_id: "slide_1", display_name: "alpha", file_size_bytes: 10, status: "ready" },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: /alpha/ })).toHaveAttribute("href", "/slides/slide_1");
  });

  it("tags development-cohort slides and tags nothing else", () => {
    render(
      <SlideBrowser
        {...baseProps}
        slides={[
          { slide_id: "slide_dev", display_name: "dev", file_size_bytes: 10, status: "ready",
            cohort_partition: "development" },
          { slide_id: "slide_2", display_name: "plain", file_size_bytes: 10, status: "ready" },
        ]}
      />,
    );
    expect(screen.getByTestId("slides-dev-cohort-slide_dev")).toHaveTextContent("development set");
    expect(screen.queryByTestId("slides-dev-cohort-slide_2")).not.toBeInTheDocument();
  });

  const three = [
    { slide_id: "slide_1", display_name: "Phổi A", file_size_bytes: 10, status: "ready" as const,
      analysis_state: "ready" as const, result_model_id: "refit_m1" },
    { slide_id: "slide_2", display_name: "beta", file_size_bytes: 10, status: "ready" as const,
      analysis_state: "running" as const, result_model_id: null },
    { slide_id: "slide_3", display_name: "gamma", file_size_bytes: 10, status: "error" as const,
      analysis_state: null, result_model_id: null },
  ];

  it("shows each slide's analysis state and links a ready one to its result", () => {
    render(<SlideBrowser {...baseProps} slides={three} />);
    expect(screen.getByTestId("slide-state-slide_1")).toHaveTextContent("Result ready");
    expect(screen.getByRole("link", { name: "View result for Phổi A" })).toHaveAttribute(
      "href", "/slides/slide_1/results?model=refit_m1");
    expect(screen.getByTestId("slide-state-slide_2")).toHaveTextContent("Analyzing");
    expect(screen.queryByRole("link", { name: "View result for beta" })).not.toBeInTheDocument();
  });

  it("keeps an unreadable slide in the list, says why, and does not link it", () => {
    render(<SlideBrowser {...baseProps} slides={three} />);
    expect(screen.getByText("The file could not be read")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /gamma/ })).not.toBeInTheDocument();
  });

  it("replaces a thumbnail that fails to load, and the slide still opens", () => {
    const { container } = render(<SlideBrowser {...baseProps} slides={three.slice(1, 2)} />);
    const img = container.querySelector("img")!;
    expect(img).toHaveAttribute("src", "/api/slides/slide_2/thumbnail.jpg");
    fireEvent.error(img);
    expect(screen.getByText("No preview")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /beta/ })).toBeInTheDocument();
  });

  it("searches by name without needing accents, and can be cleared", () => {
    render(<SlideBrowser {...baseProps} slides={three} />);
    const search = screen.getByRole("searchbox", { name: "Search slides by name" });
    fireEvent.change(search, { target: { value: "PHOI" } });
    expect(screen.getByText("Phổi A")).toBeInTheDocument();
    expect(screen.queryByText("beta")).not.toBeInTheDocument();
    expect(screen.getByTestId("slides-count")).toHaveTextContent("1 of 3 slides");
    fireEvent.change(search, { target: { value: "zzz" } });
    expect(screen.getByTestId("slides-no-match")).toHaveTextContent("zzz");
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(screen.getByText("beta")).toBeInTheDocument();
  });

  describe("delete", () => {
    afterEach(() => vi.unstubAllGlobals());
    const mine = { slide_id: "slide_4", display_name: "mine", file_size_bytes: 10, status: "ready" as const, can_delete: true };
    const click = (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));

    it("is offered only for uploaded slides, also when the file is unreadable", () => {
      render(<SlideBrowser {...baseProps} slides={[...three, { ...mine, status: "error" }]} />);
      expect(screen.getAllByRole("button", { name: /^Delete/ })).toHaveLength(1);
    });

    it("asks first, then deletes and reloads the list", async () => {
      const fetchMock = vi.fn(async () => new Response(null, { status: 204 }));
      const onRefresh = vi.fn();
      vi.stubGlobal("fetch", fetchMock);
      render(<SlideBrowser {...baseProps} onRefresh={onRefresh} slides={[mine]} />);
      await click("Delete mine");
      expect(screen.getByText(/cannot be undone/)).toBeInTheDocument();
      await click("Keep slide");
      expect(fetchMock).not.toHaveBeenCalled();
      await click("Delete mine");
      await click("Delete");
      expect(fetchMock).toHaveBeenCalledWith("/api/slides/slide_4", { method: "DELETE" });
      expect(onRefresh).toHaveBeenCalledOnce();
    });

    it("says why a slide in use cannot be deleted", async () => {
      vi.stubGlobal("fetch", vi.fn(async () =>
        new Response(JSON.stringify({ error: { code: "slide_busy", detail: "" } }), { status: 409 })));
      render(<SlideBrowser {...baseProps} slides={[mine]} />);
      await click("Delete mine");
      await click("Delete");
      expect(screen.getByRole("alert")).toHaveTextContent("being processed");
    });
  });
});
