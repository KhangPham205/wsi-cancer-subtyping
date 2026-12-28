import { describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen } from "@testing-library/react";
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
});
