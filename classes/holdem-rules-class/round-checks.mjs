import assert from "node:assert/strict";

export function checkRound(rules, accounting, { maximumSteps = 50, requireCompletion = false,
  input = { no: 1, level: 1, players: [{ id: "a", seat: 0 }, { id: "b", seat: 1 }], carry: null } } = {}) {
  const frozenInput = structuredClone(input), frozenAccounting = structuredClone(accounting);
  const first = rules.newRound(input, accounting, () => 0);
  assert.deepEqual(input, frozenInput);
  assert.deepEqual(accounting, frozenAccounting);
  assert.ok(first.round);
  assert.equal(rules.outcome(first.round), null);
  let state = first, steps = 0;
  while (rules.phase(state.round, { settleMs: 0 }).stage !== "over" && steps < maximumSteps) {
    steps++;
    const previous = state, saved = structuredClone(state), phase = rules.phase(state.round, { settleMs: 0 });
    assert.ok(["acting", "auto"].includes(phase.stage));
    assert.ok(Number.isSafeInteger(phase.settleMs) && phase.settleMs >= 0);
    if (phase.stage === "auto") {
      assert.equal(phase.actorId, null);
      assert.ok(Number.isFinite(phase.autoDelayMs) && phase.autoDelayMs >= 0);
      state = rules.step(state.round, state.ledger);
    } else {
      assert.ok(input.players.some(player => player.id === phase.actorId));
      const move = rules.defaultMove(state.round, phase.actorId);
      assert.equal(rules.parseMove(move).ok, true);
      assert.equal(rules.parseMove(null).ok, false);
      assert.equal(rules.act(state.round, state.ledger, "absent", move, { auto: false }).ok, false);
      const legal = rules.legal(state.round, phase.actorId, { paused: false });
      assert.ok(legal && typeof legal === "object");
      const prompt = rules.prompt(state.round, phase.actorId);
      assert.ok(prompt === null || typeof prompt.key === "string" && Array.isArray(prompt.args));
      assert.ok(Array.isArray(rules.records(state.round)));
      JSON.stringify(rules.publicView(state.round, null, {}));
      JSON.stringify(rules.observation(state.round, phase.actorId));
      state = rules.act(state.round, state.ledger, phase.actorId, move, { auto: false });
      assert.equal(state.ok, true);
    }
    assert.deepEqual(previous, saved);
  }
  const finished = rules.phase(state.round, { settleMs: 0 }).stage === "over";
  if (requireCompletion) assert.ok(finished, "The model fixture did not finish");
  if (finished) {
    const outcome = rules.outcome(state.round);
    assert.ok(outcome && !outcome.voided && outcome.holdMs >= 0);
    assert.equal(rules.phase(state.round, { settleMs: 0 }).actorId, null);
    const settled = structuredClone(state);
    const unchanged = rules.voidRound(state.round, state.ledger);
    assert.deepEqual(unchanged.round, settled.round);
    assert.deepEqual(unchanged.ledger, settled.ledger);
    assert.deepEqual(unchanged.outcome, outcome);
  } else {
    assert.equal(rules.outcome(state.round), null);
    const saved = structuredClone(state);
    const cancelled = rules.voidRound(state.round, state.ledger);
    assert.equal(cancelled.outcome.voided, true);
    assert.equal(rules.phase(cancelled.round, { settleMs: 0 }).stage, "over");
    assert.deepEqual(state, saved);
  }
  const beforeVoid = structuredClone(first);
  const voided = rules.voidRound(first.round, first.ledger);
  assert.equal(voided.outcome.voided, true);
  assert.equal(rules.phase(voided.round, { settleMs: 0 }).stage, "over");
  assert.deepEqual(first, beforeVoid);
  return state;
}
