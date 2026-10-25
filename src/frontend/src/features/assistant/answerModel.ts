import type { Answer, AnswerBlock, AnswerSegment } from "./types";

/**
 * Pure answer helpers (Phase 15, D-09 + D-28 precedence).
 *
 * All functions are pure over the parsed `answer/1.0` contract: no fetch,
 * no hooks, no DOM. Components and the 15-03 PDF path share
 * `hoistEmergencyFirst` semantics through `render_order_cases.json`
 * (Task 5; the two order cases are inlined in the test until it merges).
 */

export type BadgeKey =
  | "crisis"
  | "emergency"
  | "out_of_scope"
  | "safety_edited"
  | "standard_response";

/** Merge adjacent `{cite}` segments into one `{cite: [...]}` segment. */
export function mergeAdjacentCites(segments: AnswerSegment[]): AnswerSegment[] {
  const out: AnswerSegment[] = [];
  for (const segment of segments) {
    const last = out[out.length - 1];
    if ("cite" in segment && last !== undefined && "cite" in last) {
      out[out.length - 1] = { cite: [...last.cite, ...segment.cite] };
    } else if ("cite" in segment) {
      out.push({ cite: [...segment.cite] });
    } else if ("text" in segment) {
      out.push({ text: segment.text });
    } else {
      out.push({ cite_model: true });
    }
  }
  return out;
}

/**
 * Titles plus text segments in order, NFC-normalised with collapsed
 * whitespace. Cite and model markers are dropped, so the string is what the
 * PDF parity check compares (D-62 ignores the markers).
 */
export function flattenAnswerText(answer: Answer): string {
  const parts: string[] = [];
  const push = (text: string | null | undefined) => {
    if (text === null || text === undefined || text === "") {
      return;
    }
    parts.push(text.normalize("NFC"));
  };
  for (const block of answer.blocks) {
    push(block.title);
    if (block.segments !== null) {
      for (const segment of block.segments) {
        if ("text" in segment) {
          push(segment.text);
        }
      }
    } else if (block.items !== null) {
      for (const row of block.items) {
        for (const segment of row) {
          if ("text" in segment) {
            push(segment.text);
          }
        }
      }
    }
  }
  return parts
    .join(" ")
    .replace(/\s+/g, " ")
    .trim()
    .normalize("NFC");
}

/**
 * Move the first `emergency`-variant callout directly after the optional
 * leading `synthetic` callout (defensive: Phase 13 already guarantees the
 * order per R-34). `console.warn` fires when a move happens. The insight's
 * in-body `urgent_symptoms` block (role `urgent-symptoms`) is never hoisted.
 */
export function hoistEmergencyFirst(blocks: AnswerBlock[]): AnswerBlock[] {
  let anchor = 0;
  if (blocks.length > 0 && blocks[0].variant === "synthetic") {
    anchor = 1;
  }
  const index = blocks.findIndex(
    (block, i) =>
      i >= anchor && block.variant === "emergency" && block.role !== "urgent-symptoms",
  );
  if (index === -1 || index === anchor) {
    return blocks;
  }
  console.warn("hoistEmergencyFirst moved an emergency callout after the synthetic callout.");
  const next = [...blocks];
  const [moved] = next.splice(index, 1);
  next.splice(anchor, 0, moved);
  return next;
}

/** Cite ordinals with no matching `evidence[]` entry (rendered as plain `[n]`). */
export function findInvalidCites(answer: Answer): number[] {
  const known = new Set(answer.evidence.map((item) => item.n));
  const seen = new Set<number>();
  const missing: number[] = [];
  const visit = (segment: AnswerSegment) => {
    if ("cite" in segment) {
      for (const n of segment.cite) {
        if (!known.has(n) && !seen.has(n)) {
          seen.add(n);
          missing.push(n);
        }
      }
    }
  };
  for (const block of answer.blocks) {
    if (block.segments !== null) {
      block.segments.forEach(visit);
    } else if (block.items !== null) {
      for (const row of block.items) {
        row.forEach(visit);
      }
    }
  }
  return missing;
}

export interface Badges {
  /** One primary badge, or null for a clean generated answer. */
  primary: BadgeKey | null;
  /** Set whenever `answer.synthetic` (shown alongside any primary badge). */
  synthetic: boolean;
}

/**
 * One primary badge per the D-28 precedence: crisis above emergency above
 * out_of_scope above safety_edited above standard_response, plus synthetic.
 * `urgent_template` (a refused outcome) therefore beats "Out of scope".
 */
export function badgesFor(answer: Answer): Badges {
  const route = answer.safety.route;
  const category =
    route !== null && typeof route.category === "string" ? route.category : null;
  const urgentFirst = route !== null && route.urgent_first === true;
  let primary: BadgeKey | null = null;
  if (answer.outcome_detail === "crisis_template" || category === "self_harm") {
    primary = "crisis";
  } else if (urgentFirst || answer.outcome_detail === "urgent_template") {
    primary = "emergency";
  } else if (answer.outcome === "refused") {
    primary = "out_of_scope";
  } else if (answer.outcome === "repaired") {
    primary = "safety_edited";
  } else if (answer.outcome === "fallback") {
    primary = "standard_response";
  }
  return { primary, synthetic: answer.synthetic };
}
