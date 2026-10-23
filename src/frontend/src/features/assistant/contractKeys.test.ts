import { describe, expect, it } from "vitest";
import schema from "../../../../ai/tests/fixtures/generation/answer_contract.schema.json";
import { CONTRACT_KEYS } from "./parseAnswer";

/**
 * Contract-drift pin (D-03): every property of Phase 13's pinned
 * `answer_contract.schema.json` must have a whitelist entry in
 * `parseAnswer`'s `CONTRACT_KEYS`. A new contract field without a copy rule
 * fails here before it can reach a component.
 *
 * The schema arrives as a bundled JSON import (the same precedent as
 * `i18n.test.tsx` over `confidence_format_cases.json`), so no node types
 * are needed.
 */
interface SchemaDef {
  properties?: Record<string, unknown>;
}

const SCHEMA = schema as unknown as {
  properties: Record<string, unknown>;
  $defs: Record<string, SchemaDef>;
};

describe("contractKeys", () => {
  it("whitelists every top-level answer property", () => {
    const missing = Object.keys(SCHEMA.properties).filter(
      (key) => !CONTRACT_KEYS.AnswerContract.includes(key),
    );
    expect(missing).toEqual([]);
  });

  it("whitelists every property of every schema definition", () => {
    const uncovered: string[] = [];
    for (const [name, def] of Object.entries(SCHEMA.$defs)) {
      const whitelist = CONTRACT_KEYS[name];
      expect(whitelist, `no whitelist entry for schema definition ${name}`).toBeDefined();
      for (const key of Object.keys(def.properties ?? {})) {
        if (!whitelist.includes(key)) {
          uncovered.push(`${name}.${key}`);
        }
      }
    }
    expect(uncovered).toEqual([]);
  });
});
