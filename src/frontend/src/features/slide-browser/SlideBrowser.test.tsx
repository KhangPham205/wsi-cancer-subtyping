import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { SlideBrowser } from "./SlideBrowser";

const baseProps = {
  loading: false,
  error: null as string | null,
  selectedId: null as string | null,
  onSelect: vi.fn(),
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

  it("renders slides and reports selection on click", () => {
    const onSelect = vi.fn();
    render(
      <SlideBrowser
        {...baseProps}
        onSelect={onSelect}
        slides={[
          { slide_id: "slide_1", display_name: "alpha", file_size_bytes: 10, status: "ready" },
        ]}
      />,
    );
    fireEvent.click(screen.getByText("alpha"));
    expect(onSelect).toHaveBeenCalledWith("slide_1");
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
