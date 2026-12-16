import { assert, load } from "./runtime.mjs";
import { checkRound } from "./round-checks.mjs";
import { ledger } from "./ledger.mjs";
import { createGameRules as grid } from "./reference.mjs";

const module = await load("server/index.ts");
assert.equal(module.GAME_MODEL?.stateVersion, 1, "The game state revision needs a class-owned construction fixture");
assert.ok(["texas-holdem", "noughts-crosses"].includes(module.GAME_MODEL?.id), "The game model needs a class-owned construction fixture");
const cards = [..."23456789TJQKA"].flatMap(rank => [..."cdhs"].map(suit => rank + suit));
const accounting = { settings: ledger.validateSettings({ seats: 9 }), issued: 2000, stakes: ["a", "b"].map((id, seat) => ({
  id, seat, stack: 1000, bet: 0, totalIn: 0, folded: false,
})) };
const rules = module.createGameRules({
  ledger,
  ranking: new Proxy({}, { get() { throw new Error("Uncontested rounds do not rank cards"); } }),
  deck: { createShuffledDeck() { return { draw: cards, burned: [] }; } },
  schedule: { levelInfo() { return { values: { sb: 25, bb: 50 } }; } },
});
const completed = checkRound(rules, module.GAME_MODEL.id === "noughts-crosses" ? null : accounting,
  { maximumSteps: module.GAME_MODEL.id === "noughts-crosses" ? 9 : 50, requireCompletion: true });
if (module.GAME_MODEL.id === "texas-holdem") {
  assert.equal(rules.outcome(completed.round).result.uncontested, true);
  assert.deepEqual(completed.ledger.stakes.map(row => row.stack), [975, 1025]);
} else {
  assert.equal(rules.outcome(completed.round).result.winnerId, "a");
  assert.equal(completed.ledger, null);
}
checkRound(grid(), null, { maximumSteps: 9, requireCompletion: true });
console.log("Shared round lifecycle passed for the candidate and a non-wagering board game");
