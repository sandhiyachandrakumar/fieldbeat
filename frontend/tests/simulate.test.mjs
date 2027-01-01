// Unit tests for the recovery simulator (run with: npm test).
import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_ASSUMPTIONS, sensitivity, simulate,
} from "../src/simulate.js";

const outlets = [
  { outlet_id: "A", bdm_id: "B1", bdm_name: "One", segment: "Declining", at_risk: 100000 },
  { outlet_id: "B", bdm_id: "B1", bdm_name: "One", segment: "Quiet", at_risk: 300000 },
  { outlet_id: "C", bdm_id: "B2", bdm_name: "Two", segment: "Declining", at_risk: 50000 },
];
const base = { ...DEFAULT_ASSUMPTIONS, capacity: 1, weeks: 1 };

test("zero capacity recovers nothing", () => {
  const out = simulate(outlets, { ...base, capacity: 0 });
  assert.equal(out.totals.recovered, 0);
  assert.equal(out.totals.share, 0);
});

test("unlimited capacity recovers expected value of every outlet", () => {
  const out = simulate(outlets, { ...base, capacity: 100, weeks: 10 });
  const want = 100000 * 0.35 + 300000 * 0.15 + 50000 * 0.35;
  assert.ok(Math.abs(out.totals.recovered - want) < 1e-6);
  assert.equal(out.totals.covered, 3);
});

test("a budget below the visits an outlet needs covers nothing", () => {
  const out = simulate(outlets, { ...base, capacity: 1, weeks: 1 });
  assert.equal(out.totals.covered, 0);
});

test("best return picks the better outlet per visit", () => {
  const a = { ...base, capacity: 2, weeks: 1 };
  const out = simulate(outlets.slice(0, 2), a);
  // A: 35000 over 2 visits; B: 45000 over 3 visits, so A wins on return.
  assert.equal(out.totals.recovered, 35000);
});

test("declining first ignores a larger quiet outlet", () => {
  const a = { ...base, capacity: 3, weeks: 1, strategy: "declining_first" };
  const out = simulate(outlets.slice(0, 2), a);
  assert.equal(out.totals.recovered, 35000);
});

test("recovery never goes down as capacity rises", () => {
  const points = sensitivity(outlets, base, [0, 1, 2, 3, 5, 8, 20]);
  for (let i = 1; i < points.length; i += 1) {
    assert.ok(points[i].recovered >= points[i - 1].recovered);
  }
});

test("totals add up", () => {
  const out = simulate(outlets, { ...base, capacity: 4, weeks: 2 });
  assert.ok(Math.abs(out.totals.recovered + out.totals.remaining
    - out.totals.atRisk) < 1e-6);
  assert.ok(out.totals.visitsUsed <= out.perBdm.reduce((s, g) => s + g.budget, 0));
});
