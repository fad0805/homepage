// Mini-game helpers for the memo page. Results are formatted here so the
// phrasing stays fixed in code; only the user's message list is dynamic.

export type DiceSpec = {
  count: number;
  sides: number;
};

export type CoinSide = "앞면" | "뒷면";

export const MEMO_GAME_MESSAGE_MAX_ITEMS = 50;
export const MEMO_GAME_MESSAGE_MAX_LENGTH = 1000;
export const MEMO_GAME_MESSAGE_ITEM_MAX_LENGTH = 200;
export const MEMO_GAME_TITLE_MAX_LENGTH = 60;
export const MEMO_GAME_DICE_MAX_COUNT = 20;
export const MEMO_GAME_DICE_MAX_SIDES = 1000;

const EXPLICIT_DELIMITER_RE = /[\n\r,，、/|·]/;
const EXPLICIT_SPLIT_RE = /[\n\r,，、/|·]+/;
const WHITESPACE_SPLIT_RE = /\s+/;
const DICE_RE = /^\s*(\d{1,3})\s*[dD]\s*(\d{1,4})\s*$/;

function randomInt(maxExclusive: number): number {
  if (maxExclusive <= 1) return 0;

  const range = 0x1_0000_0000;
  const limit = range - (range % maxExclusive);
  const buffer = new Uint32Array(1);

  do {
    crypto.getRandomValues(buffer);
  } while (buffer[0] >= limit);

  return buffer[0] % maxExclusive;
}

/**
 * Split a free-form message list.
 *
 * Comma, slash, pipe, middle dot and newline are explicit delimiters. When at
 * least one of them exists, spaces are kept so a phrase can contain spaces.
 * Otherwise every whitespace run separates messages.
 */
export function parseMessageOptions(input: string): string[] {
  const text = input.trim();
  if (!text) return [];

  const parts = EXPLICIT_DELIMITER_RE.test(text)
    ? text.split(EXPLICIT_SPLIT_RE)
    : text.split(WHITESPACE_SPLIT_RE);

  const seen = new Set<string>();
  const options: string[] = [];

  for (const part of parts) {
    const value = part.trim();
    if (!value || seen.has(value)) continue;
    seen.add(value);
    options.push(value);
  }

  return options;
}

export function parseDiceNotation(value: string): DiceSpec | null {
  const match = value.match(DICE_RE);
  if (!match) return null;

  const count = Number(match[1]);
  const sides = Number(match[2]);

  if (
    !Number.isInteger(count) ||
    !Number.isInteger(sides) ||
    count < 1 ||
    count > MEMO_GAME_DICE_MAX_COUNT ||
    sides < 2 ||
    sides > MEMO_GAME_DICE_MAX_SIDES
  ) {
    return null;
  }

  return { count, sides };
}

export function pickRandom<T>(items: readonly T[]): T | null {
  if (items.length === 0) return null;
  return items[randomInt(items.length)];
}

export function rollDice(spec: DiceSpec): number[] {
  return Array.from({ length: spec.count }, () => randomInt(spec.sides) + 1);
}

export function flipCoin(): CoinSide {
  return randomInt(2) === 0 ? "앞면" : "뒷면";
}

export function formatDiceNotation(spec: DiceSpec): string {
  return `${spec.count}d${spec.sides}`;
}

export function formatMessageMemo(message: string, title?: string): string {
  const trimmedTitle = title?.trim();
  if (trimmedTitle) {
    return `🎯 **${trimmedTitle}** → **${message}**`;
  }

  return `🎯 메시지 뽑기 → **${message}**`;
}

export function formatDiceMemo(
  spec: DiceSpec,
  rolls: readonly number[],
): string {
  const notation = formatDiceNotation(spec);

  if (rolls.length === 1) {
    return `🎲 주사위 ${notation} → **${rolls[0]}**`;
  }

  const total = rolls.reduce((sum, roll) => sum + roll, 0);
  return `🎲 주사위 ${notation} → ${rolls.join(", ")} = **${total}**`;
}

export function formatCoinMemo(side: CoinSide): string {
  return `🪙 동전 → **${side}**`;
}
