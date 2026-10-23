import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { AnswerRenderer } from "./AnswerRenderer";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { EvidenceDrawerProvider } from "./EvidenceDrawerContext";
import { parseAnswer } from "./parseAnswer";
import attributionMixVi from "./__fixtures__/answers/attribution_mix_vi.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import xss from "./__fixtures__/answers/xss.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const TEXTS = {
  lang: "en",
  texts: {
    "evidence.grounding_only": "Only grounded passages are shown.",
    "evidence.fixture_warning": "Test fixture — not medical guidance.",
    "evidence.source_revoked": "This source was revoked.",
    "attribution.original_language": "Original language: {language_name}.",
  },
  unverified_keys: [],
};

function stubFetch(chunkStatus: string, chunkOk = true) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown) => {
      const href = String(url);
      if (href.includes("/api/assistant/safety-texts")) {
        return Promise.resolve(
          new Response(JSON.stringify(TEXTS), { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (href.includes("/api/evidence/")) {
        if (!chunkOk) {
          return Promise.resolve(new Response("{}", { status: 404 }));
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({
              index_id: "idx_0123456789abcdef",
              chunk_id: "chk_aaaaaaaaaaaaaaaa",
              source_status: chunkStatus,
              fixture: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.reject(new Error(`unexpected fetch ${href}`));
    }),
  );
}

function renderDrawer(fixture: unknown, chipTestId: string) {
  const answer = parseAnswer(fixture);
  render(
    <I18nProvider>
      <EvidenceDrawerProvider>
        <AnswerRenderer answer={answer} answerKey="key-1" />
        <EvidenceDrawer />
      </EvidenceDrawerProvider>
    </I18nProvider>,
  );
  fireEvent.click(screen.getByTestId(chipTestId));
}

describe("EvidenceDrawer", () => {
  it("opens at n with heading focus and lists every item", () => {
    stubFetch("active");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    const drawer = screen.getByTestId("evidence-drawer");
    expect(drawer.tagName).toBe("ASIDE");
    const heading = screen.getByText("Evidence");
    expect(document.activeElement).toBe(heading);
    expect(screen.getByTestId("evidence-item-1")).toBeDefined();
    expect(screen.getByTestId("evidence-item-2")).toBeDefined();
  });

  it("returns focus to the invoking chip on Esc", () => {
    stubFetch("active");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    const chip = screen.getByTestId("cite-chip-1");
    fireEvent.keyDown(screen.getByTestId("evidence-drawer"), { key: "Escape" });
    expect(screen.queryByTestId("evidence-drawer")).toBeNull();
    expect(document.activeElement).toBe(chip);
  });

  it("shows the snippet lang with the original-language note in a VI answer", async () => {
    stubFetch("active");
    renderDrawer(attributionMixVi, "cite-chip-2");
    const snippet = screen.getByTestId("evidence-item-2").querySelector("blockquote");
    expect(snippet?.getAttribute("lang")).toBe("en");
    expect(await screen.findAllByText("Original language: en.")).toHaveLength(2);
  });

  it("links https-only with rel and never links javascript urls", () => {
    stubFetch("active");
    renderDrawer(xss, "cite-chip-1");
    const item = screen.getByTestId("evidence-item-1");
    const anchors = item.querySelectorAll("a");
    for (const anchor of Array.from(anchors)) {
      expect(anchor.getAttribute("href")?.startsWith("https://")).toBe(true);
      expect(anchor.getAttribute("rel")).toContain("noopener");
      expect(anchor.getAttribute("target")).toBe("_blank");
    }
    expect(item.textContent).not.toContain("javascript:");
  });

  it("shows the translation notice only in VI, the credit line always", async () => {
    stubFetch("active");
    renderDrawer(attributionMixVi, "cite-chip-1");
    expect(await screen.findByText("Bản dịch từ tiếng Anh; văn bản gốc tiếng Anh mới có giá trị.")).toBeDefined();
    expect(screen.getByTestId("evidence-drawer").textContent).toContain("Source: National Cancer Institute.");
    cleanup();
    stubFetch("active");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    expect(screen.queryByText("Bản dịch từ tiếng Anh; văn bản gốc tiếng Anh mới có giá trị.")).toBeNull();
    expect(screen.getByTestId("evidence-drawer").textContent).toContain("Source: National Cancer Institute.");
  });

  it("shows the CDC no_endorsement and the NHS as-at", () => {
    stubFetch("active");
    renderDrawer(attributionMixVi, "cite-chip-2");
    const drawer = screen.getByTestId("evidence-drawer").textContent ?? "";
    expect(drawer).toContain("do not necessarily represent the official position of the CDC");
    expect(drawer).toContain("22/10/2024");
  });

  it("shows grounding_only for withheld snippets with citation and licence intact", async () => {
    stubFetch("active");
    renderDrawer(attributionMixVi, "cite-chip-3");
    const item = screen.getByTestId("evidence-item-3");
    expect(await screen.findByText("Only grounded passages are shown.")).toBeDefined();
    expect(item.textContent).toContain("National Health Service. Lung Cancer Overview. 2024.");
    expect(item.textContent).toContain("OGL UK 3.0");
  });

  it("shows the fixture badge from evidence.fixture", async () => {
    stubFetch("active");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    expect(await screen.findAllByText("Test fixture — not medical guidance.")).toHaveLength(2);
  });

  it("shows KG breadcrumbs plus retrieval signals", () => {
    stubFetch("active");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    const item = screen.getByTestId("evidence-item-1").textContent ?? "";
    expect(item).toContain("nsclc → treated_by → surgery");
    expect(item).toContain("rank 0");
    expect(item).toContain("0.91");
    expect(item).toContain("dense");
    expect(item).toContain("next_steps");
  });

  it("adds the revoked badge from the chunk endpoint keyed by provenance.index_version", async () => {
    stubFetch("revoked");
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    expect(await screen.findAllByText("This source was revoked.")).toHaveLength(2);
  });

  it("stays silent on a fixture-mode 404 from the chunk endpoint", async () => {
    stubFetch("active", false);
    renderDrawer(insightGeneratedEn, "cite-chip-1");
    expect(screen.getByTestId("evidence-drawer")).toBeDefined();
    expect(screen.queryByText("This source was revoked.")).toBeNull();
  });
});
