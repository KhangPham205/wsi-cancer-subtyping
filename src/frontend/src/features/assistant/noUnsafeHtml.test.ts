import { describe, expect, it } from "vitest";

/**
 * XSS-by-construction gate (Phase 15, D-15): no model or evidence text may
 * reach the DOM as HTML. Every src ts/tsx module (this file included) is
 * scanned for dangerouslySetInnerHTML-style attributes, innerHTML
 * assignments, and markdown renderers.
 *
 * (No backticks are used in this file: a comment backtick combined with the
 * brace glob below breaks the esbuild transform on this toolchain.)
 *
 * The patterns are assembled from fragments so this file never contains
 * the joined literals itself. Baseline: zero matches (verified 2026-09-29).
 */
const SOURCES = import.meta.glob("../../**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const FRAGMENTS: string[][] = [
  ["dangerously", "SetInnerHTML"],
  ["\\.inner", "HTML\\s*="],
  ["react-", "markdown"],
  ["markdown", "-it"],
  ["\\bmark", "ed\\("],
];

describe("noUnsafeHtml", () => {
  it("finds no HTML or markdown renderer in src", () => {
    const hits: string[] = [];
    for (const [path, text] of Object.entries(SOURCES)) {
      if (typeof text !== "string") {
        continue;
      }
      for (const parts of FRAGMENTS) {
        const pattern = new RegExp(parts.join(""));
        if (pattern.test(text)) {
          hits.push(`${path}: ${parts.join("")}`);
        }
      }
    }
    expect(hits).toEqual([]);
  });
});
