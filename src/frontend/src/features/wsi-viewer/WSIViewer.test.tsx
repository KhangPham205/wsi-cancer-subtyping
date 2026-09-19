import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";

// Minimal OpenSeadragon mock: records destroy() so we can verify cleanup.
const destroyMock = vi.fn();
vi.mock("openseadragon", () => {
  const makeViewer = () => ({
    addHandler: vi.fn(),
    removeHandler: vi.fn(),
    addOnceHandler: vi.fn(),
    open: vi.fn(),
    close: vi.fn(),
    destroy: destroyMock,
    viewport: { getZoom: () => 1, pointFromPixel: (p: unknown) => p },
    world: { getItemCount: () => 0, getItemAt: () => null },
  });
  const OSD = makeViewer as unknown as {
    (cfg: unknown): ReturnType<typeof makeViewer>;
    Point: new (x: number, y: number) => { x: number; y: number };
  };
  (OSD as { Point: unknown }).Point = class {
    x: number;
    y: number;
    constructor(x: number, y: number) {
      this.x = x;
      this.y = y;
    }
  };
  return { default: OSD };
});

const { WSIViewer } = await import("./WSIViewer");

describe("WSIViewer", () => {
  beforeEach(() => destroyMock.mockClear());

  it("renders an idle state with no slide", () => {
    render(<WSIViewer slideId={null} />);
    expect(screen.getByTestId("wsi-viewer")).toBeInTheDocument();
  });

  it("creates and destroys the OpenSeadragon viewer on unmount", () => {
    const { unmount } = render(<WSIViewer slideId={null} />);
    unmount();
    expect(destroyMock).toHaveBeenCalledTimes(1);
  });
});
