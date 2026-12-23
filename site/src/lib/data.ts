// Small helpers over the exported data. Numbers shown on the site come from here, never typed into copy.
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { routes } from './routes';
import { getCollection, type CollectionEntry } from 'astro:content';
import metaJson from '../data/meta.json';
import findingsJson from '../data/findings.json';
import headToHeadJson from '../data/head_to_head.json';

export type Model = CollectionEntry<'models'>['data'];
export type Match = CollectionEntry<'matches'>['data'];
export type Draft = CollectionEntry<'drafts'>['data'];

export async function allDrafts(): Promise<Draft[]> {
  return (await getCollection('drafts')).map((e) => e.data);
}

export const meta = metaJson;
type H2H = { a: string; b: string; games: number; a_wins: number; b_wins: number; draws: number };
/** Head-to-head records on one leaderboard. */
export const headToHeadFor = (board: string): H2H[] => (headToHeadJson as Record<string, H2H[]>)[board] ?? [];

export type Board = { id: string; title: string; description: string; category: string | null; bench: string | null; versions: string[]; anchor: string; archived?: boolean; rated_matches: number; models: number;
  exclusions?: { config_id: string; why: string }[]; credit_funded?: Record<string, string>;
  thinking_tagged?: string[];  // c6: the models carrying the thinking tag
  // c6: games void because a request outgrew the context the harness serves a model with, and where that happens
  void_context_matches?: number;
  context_limits?: { who: string; room_tokens: number; turn: number | null; from_versions: string[] }[] };
/** The rankings: one per benchmark, each fitted over the rated games of that benchmark's ruleset versions only. */
export const boards = meta.leaderboards as Board[];

export type Bench = { id: string; title: string; tagline: string; description: string; status: string; boards: string[]; main: string | null; archived?: boolean; rated_matches: number; models: number };
/** The benchmark families, presented like SWE-bench's: each has a page and a leaderboard tab; its first board is its main one. */
export const benches = (meta.benches ?? []) as Bench[];
export const liveBenches = benches.filter((b) => b.status === 'live' && b.main);
export const boardById = (id: string) => boards.find((b) => b.id === id);
/** The leaderboard at /leaderboard/: the first live bench's main board (the first board if there are no benches). */
export const mainBoard = (liveBenches[0] && boardById(liveBenches[0].main!)) || boards[0];
export const benchOf = (board: Board) => benches.find((b) => b.id === board.bench) ?? null;
/** A bench's current leaderboards (main first); superseded versions are on the archive page. */
export const benchBoards = (bench: Bench) => bench.boards.map(boardById).filter((b): b is Board => !!b && !b.archived);
/** Where a board lives: a benchmark's current board is the benchmark's page; the rest are under /leaderboard/. */
export const boardHref = (board: Board) => {
  const bench = benches.find((b) => b.main === board.id);
  return bench ? routes.bench(bench.id) : routes.board(board.id);
};
/** A cost in dollars, rounded up to a tenth of a cent so a paid model never reads as $0; 'free' only when it cost
 *  nothing (local models, free tiers). The tolerance keeps 0.013 from rounding up to 0.014. */
export const fmtCost = (usd: number | null) =>
  usd === null ? '—' : usd > 0 ? `$${(Math.ceil(usd * 1000 - 1e-9) / 1000).toFixed(3)}` : 'free';
/** The leaderboard: the main benchmark's page. */
export const leaderboardHref = () => routes.bench(liveBenches[0].id);
export const archivedBoards = (bench: Bench) => bench.boards.map(boardById).filter((b): b is Board => !!b && !!b.archived);

type Finding = { id: string; show: boolean; [key: string]: unknown };
export const findings: Record<string, Finding> = Object.fromEntries(
  (findingsJson as Finding[]).map((f) => [f.id, f]),
);

export async function allModels(): Promise<Model[]> {
  return (await getCollection('models')).map((e) => e.data);
}

/** The models on one leaderboard, with that board's figures, best first; unrated ones last. A model whose games there
 *  were all voided or excluded has an entry (its counts) but no row. A model's own fields repeat its home board's
 *  figures, so any figure this board lacks is dropped: a one-ladder board must not show another's Mirror rating. */
export async function boardModels(board: string = mainBoard.id): Promise<Model[]> {
  const all = await allModels();
  const figures = new Set(all.flatMap((m) => Object.values(m.boards).flatMap(Object.keys)));
  return all
    .filter((m) => m.boards[board]?.games)
    .map((m) => ({ ...(Object.fromEntries(Object.entries(m).filter(([k]) => !figures.has(k))) as Model), ...m.boards[board] }))
    .sort((a, b) => (b.rating ?? -Infinity) - (a.rating ?? -Infinity));
}

export async function modelsById(): Promise<Map<string, Model>> {
  return new Map((await allModels()).map((m) => [m.config_id, m]));
}

export type MatchEntry = { slug: string; data: Match };

/** A match's hidden reasoning traces, by decision number ({} when it has none): from reasoning/<match id>.json,
 *  read by that match's page alone, since the build can't hold every trace at once. */
export function reasoningTraces(matchId: string): Record<string, string> {
  const path = join(process.cwd(), 'src', 'data', 'reasoning', `${matchId}.json`);
  return existsSync(path) ? JSON.parse(readFileSync(path, 'utf-8')) : {};
}

/** Matches newest first; `slug` is the URL segment under /matches/ or /retracted/. */
export async function matchEntries(collection: 'matches' | 'retracted' = 'matches'): Promise<MatchEntry[]> {
  return (await getCollection(collection))
    .map((e) => ({ slug: e.id, data: e.data }))
    .sort((a, b) => b.data.id.localeCompare(a.data.id));
}

export const fmtDuration = (s: number) => (s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`);

export const fmtRating = (r: number | null) => (r === null ? '—' : Math.round(r).toString());
export const fmtPct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;
export const fmtInt = (n: number) => n.toLocaleString('en-US');

/** A model's wins–losses(–draws) on one of a two-ladder board's ladders: own-team games are recorded per draft, and
 *  every other rated game there is a mirror. `winRate` is what the column sorts by (-1: no games). */
export function ladderRecord(m: Model, ladder: 'own_team' | 'mirror'): { text: string; winRate: number } {
  const [wins, losses, draws] = (['wins', 'losses', 'draws'] as const).map((k) => {
    const own = (m.drafts ?? []).reduce((n, d) => n + d[k], 0);
    return ladder === 'own_team' ? own : m[k] - own;
  });
  const games = wins + losses + draws;
  return games ? { text: `${wins}–${losses}${draws ? `–${draws}` : ''}`, winRate: (wins + draws / 2) / games } : { text: '—', winRate: -1 };
}

export function roleLabel(role: string): string | null {
  return { anchor: 'anchor', sparring: 'sparring partner', control: 'control group' }[role] ?? null;
}

/** What a role tag means, for its tooltip (`type`: which control bot it is). */
export function roleTitle(role: string, type?: string): string | undefined {
  if (role === 'control') {
    // what every control is, then what this one measures
    const general = 'Control group: a scripted bot every model plays. It follows fixed rules instead of judgement, so it sets a bar to measure against.';
    const specific = type === 'pokechamp'
      ? 'This one searches: it simulates one turn of every move and switch against the replies it expects, and plays the safest. A model below it plays worse than a simple calculator.'
      : 'This one picks random moves. A model below it is probably broken, not just bad.';
    return `${general} ${specific}`;
  }
  return {
    anchor: 'The fixed point of the rating scale: pinned at 1500, so every other rating is measured against it',
    sparring: 'Plays every new model during placement, so the top of the table has a strong common opponent',
  }[role];
}

/** c6's thinking tag, as a model's board entry exports it (thinking_tag.py). */
export type ThinkingTag = NonNullable<Model['thinking_tag']>;
// The /methods section the board's ∞ marker links to
export const THINKING_TAG_ANCHOR = 'thinking-tag';
// The tag's label, in one place (the maintainer's wording, 7 Dec): change this line to reword it
export const thinkingTagLabel = (t: ThinkingTag) =>
  `Thinks far past the budget: ${fmtPct(t.share ?? 0)} of battle answers used ${fmtInt(t.line_tokens)} or more thinking tokens`;
/** Its counts, what it was asked for and whether it is final, for a tooltip or a table. */
export const thinkingTagDetail = (t: ThinkingTag) =>
  `${fmtInt(t.at_or_over)} of ${fmtInt(t.attempts)} battle attempts` +
  (t.no_count ? `, ${fmtInt(t.no_count)} without a count` : '') + (t.asked ? `; asked: ${t.asked}` : '') +
  (t.provisional ? '; provisional: the run has games left for it' : '');

export const provisionalTitle = (games: number) =>
  `Fewer than ${games} rated games: the rating is an early estimate and can still move a lot`;

/** The contestants: language models and decision models (the rest are scripted bots). */
export const isModel = (m: { type: string }) => m.type === 'direct_llm' || m.type === 'decision';

/** "2026-10-07" from the export's "20261007". */
/** A release date (YYYY-MM-DD) as "12 October 2026". */
export const fmtLongDate = (d: string) =>
  new Date(`${d}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

export const fmtDate = (d: string) => (d.length === 8 ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}` : d);

export function winner(match: Match) {
  return match.players.find((p) => p.role === match.winner_role) ?? null;
}

/** An API model's precision isn't published: who served its requests instead, for the tooltip. */
export function servedTitle(upstreams: { name: string; share: number }[]): string {
  const who = upstreams.length ? ` Served by ${upstreams.map((u) => `${u.name} (${fmtPct(u.share)})`).join(', ')}.` : '';
  return `Run by its provider through their API: the precision of the weights they serve is not published.${who}`;
}

/** What a quantization label means, for its tooltip: local models run with their weights compressed to fit the GPU. */
export function quantTitle(q: string): string {
  const what: Record<string, string> = {
    PQ2_0: "PrismML's 2-bit format for ternary weights: every weight is −1, 0 or +1, packed two bits each. Bonsai is a ternary model, so this is its own format, not a squeezed copy.",
    MXFP4: 'A 4-bit floating-point format (microscaling FP4): the form OpenAI released GPT-OSS in.',
    Q4_K_M: "llama.cpp's 4-bit format (K-quant, medium): about a third of the full model's size, slightly less precise than it.",
    Q8_0: "llama.cpp's 8-bit format: about half the full model's size and nearly as precise.",
    'UD-Q4_K_M': "Unsloth's dynamic version of llama.cpp's 4-bit format: the layers that matter most are kept at higher precision.",
  };
  return `Quantization: we run this model on our own GPU with its weights stored compressed. ${what[q] ?? `${q} is the format used.`}`;
}
