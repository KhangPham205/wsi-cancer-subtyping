import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { UploadPanel } from "./UploadPanel";
import { UploadProvider } from "./UploadProvider";

class FakeXhr {
  static last: FakeXhr | null = null;
  upload: { onprogress?: (e: { loaded: number }) => void } = {};
  headers: Record<string, string> = {};
  url = "";
  status = 0;
  responseText = "";
  aborted = false;
  onload = () => undefined as void;
  onerror = () => undefined as void;
  onabort = () => undefined as void;
  constructor() {
    FakeXhr.last = this;
  }
  open(_method: string, url: string) {
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  send() {}
  abort() {
    this.aborted = true;
    this.onabort();
  }
  answer(status: number, body: unknown) {
    this.status = status;
    this.responseText = typeof body === "string" ? body : JSON.stringify(body);
    this.onload();
  }
}

let check: () => Response;
beforeEach(() => {
  FakeXhr.last = null;
  check = () => new Response(JSON.stringify({ stored_name: "x" }));
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
  vi.stubGlobal("fetch", vi.fn(async () => check()));
});
afterEach(() => vi.unstubAllGlobals());

const file = new File(["0123456789"], "ca phổi.svs");
const show = () => render(<MemoryRouter><UploadProvider><UploadPanel /></UploadProvider></MemoryRouter>);
const choose = () => act(async () => void fireEvent.change(screen.getByTestId("upload-input"), { target: { files: [file] } }));

describe("UploadPanel", () => {
  it("shows progress, then links to the new slide, and keeps the file name out of the URL", async () => {
    show();
    await choose();
    const xhr = FakeXhr.last!;
    expect(xhr.url).toBe("/api/uploads");
    expect(decodeURIComponent(xhr.headers["X-Upload-Filename"])).toBe("ca phổi.svs");
    act(() => xhr.upload.onprogress!({ loaded: 5 }));
    expect(screen.getByRole("progressbar", { name: "Uploading ca phổi.svs" })).toHaveAttribute("value", "5");
    expect(screen.getByText("5 B of 10 B")).toBeInTheDocument();
    act(() => xhr.upload.onprogress!({ loaded: 10 }));
    expect(screen.getByText("Checking the file…")).toBeInTheDocument();
    await act(async () => xhr.answer(201, { slide_id: "slide_9", display_name: "ca phổi" }));
    expect(screen.getByRole("status")).toHaveTextContent("ca phổi was added.");
    expect(screen.getByRole("link", { name: "Open slide" })).toHaveAttribute("href", "/slides/slide_9");
  });

  it("does not send a file the server would refuse", async () => {
    check = () => new Response(JSON.stringify({ error: { code: "slide_exists", detail: "" } }), { status: 409 });
    show();
    await choose();
    expect(FakeXhr.last).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent("already uploaded");
  });

  it("explains a damaged file and a lost connection", async () => {
    show();
    await choose();
    await act(async () => FakeXhr.last!.answer(500, { error: { code: "slide_corrupted", detail: "" } }));
    expect(screen.getByRole("alert")).toHaveTextContent("damaged or incomplete");
    await choose();
    await act(async () => FakeXhr.last!.answer(502, "<html>bad gateway</html>"));
    expect(screen.getByRole("alert")).toHaveTextContent("connection to the server was lost");
  });

  it("can be cancelled, and warns before the tab closes only while sending", async () => {
    show();
    const leaving = () => !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    expect(leaving()).toBe(false);
    await choose();
    expect(leaving()).toBe(true);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Cancel upload" })));
    expect(FakeXhr.last!.aborted).toBe(true);
    expect(screen.queryByTestId("upload-sending")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(leaving()).toBe(false);
  });

  it("accepts a dropped file", async () => {
    show();
    await act(async () => void fireEvent.drop(screen.getByTestId("upload-panel"), { dataTransfer: { files: [file] } }));
    expect(FakeXhr.last).not.toBeNull();
  });
});
