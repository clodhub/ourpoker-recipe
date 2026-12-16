const copy = value => structuredClone(value);
export const GAME_MODEL = Object.freeze({ id: "noughts-crosses", stateVersion: 1 });
const lines = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];

export function createGameRules() {
  const over = round => round.voided || round.winnerId !== null || round.board.every(value => value !== null);
  const actor = round => over(round) ? null : round.players[round.turn % 2].id;
  const parseMove = input => input && typeof input === "object" && !Array.isArray(input)
    && [Object.prototype, null].includes(Object.getPrototypeOf(input))
    && Object.keys(input).length === 2 && Object.keys(input).every(key => ["type", "cell"].includes(key))
    && input.type === "place" && Number.isInteger(input.cell) && input.cell >= 0 && input.cell < 9
    ? { ok: true, move: { type: "place", cell: input.cell }, needsTurn: true } : { ok: false };
  const outcome = round => over(round) ? {
    holdMs: 0, voided: round.voided, result: { winnerId: round.winnerId, draw: !round.voided && round.winnerId === null },
    historyEntry: { winnerId: round.winnerId },
  } : null;
  return {
    optionNames: [],
    newRound(input, ledger) {
      if (!input || input.players?.length !== 2 || new Set(input.players.map(player => player.id)).size !== 2
          || new Set(input.players.map(player => player.seat)).size !== 2
          || input.players.some(player => typeof player.id !== "string" || !player.id || !Number.isSafeInteger(player.seat) || player.seat < 0)
          || !Number.isSafeInteger(input.no) || input.no < 1) throw new RangeError("Two distinct players and a positive round number are required");
      return { round: { no: input.no, players: copy(input.players), board: Array(9).fill(null), turn: 0, winnerId: null,
        voided: false, lastActorId: null }, ledger: copy(ledger), carry: null };
    },
    phase(round, pacing) {
      return { stage: over(round) ? "over" : "acting", actorId: actor(round), settleMs: over(round) ? 0 : pacing.settleMs,
        autoDelayMs: null, event: round.lastActorId === null ? null : "place", lastActorId: round.lastActorId };
    },
    parseMove,
    act(round, ledger, playerId, input) {
      const parsed = parseMove(input);
      if (!parsed.ok) return { ok: false, code: "badRequest" };
      if (over(round)) return { ok: false, code: "wrongPhase" };
      if (actor(round) !== playerId) return { ok: false, code: "notYourTurn" };
      if (round.board[parsed.move.cell] !== null) return { ok: false, code: "notAllowed" };
      const next = copy(round);
      next.board[parsed.move.cell] = playerId;
      next.lastActorId = playerId;
      next.turn++;
      if (lines.some(line => line.every(cell => next.board[cell] === playerId))) next.winnerId = playerId;
      return { ok: true, round: next, ledger: copy(ledger) };
    },
    defaultMove(round) { return { type: "place", cell: round.board.indexOf(null) }; },
    step() { throw new RangeError("This game has no automatic phase"); },
    outcome,
    voidRound(round, ledger) {
      if (over(round)) return { round: copy(round), ledger: copy(ledger), outcome: outcome(round) };
      const next = { ...copy(round), voided: true, winnerId: null };
      return { round: next, ledger: copy(ledger), outcome: outcome(next) };
    },
    observation(round) { return copy(round); },
    records() { return []; },
    publicView(round) { return copy(round); },
    legal(round, viewerId, context) {
      return { cells: context.paused || actor(round) !== viewerId ? [] : round.board.flatMap((value, index) => value === null ? [index] : []) };
    },
    prompt(round, viewerId) {
      return actor(round) === viewerId ? { key: "place", args: [], text: "Choose an empty square" } : null;
    },
  };
}
