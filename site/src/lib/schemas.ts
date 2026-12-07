// The shapes of the exported data (src/data, from `rotomarena export-site`). Zod drops any key a schema doesn't
// declare, silently, so a field the export adds must be declared here too: scripts/check-data.mts parses the export
// through these schemas and fails on any key that would be lost. Imported by content.config.ts and by that script.
import { z } from 'astro/zod';

const player = z.object({
  config_id: z.string(),
  display_name: z.string(),
  agent_type: z.string(),
  provider: z.string().nullable(),
  model: z.string().nullable(),
  model_key: z.string().nullable(), // the weights' id across games and providers ('org/model'); null for bots
  quantization: z.string().nullable(),
  role: z.string(),
  username: z.string().optional(), // its Showdown name in this game (with a lane number in parallel games)
  replay_name: z.string().optional(), // the replay's trainer label: its display name, or username in a mirror match
  team: z.string(),
  autopilot_rate: z.number(),
  // recorded from c6: whose draft it played, which one (1-based) and the team's hash; what its requests sent
  draft_owner: z.string().optional(),
  draft_index: z.number().optional(),
  team_hash: z.string().optional(),
  thinking_sent: z.record(z.string(), z.unknown()).optional(),
  temperature_sent: z.number().nullable().optional(),
});

// One try of a turn (from c6): what was sent and what came back
const attemptRecord = z.object({
  finish_reason: z.string().optional(),
  upstream: z.string().optional(),
  served_model: z.string().optional(),
  thinking_sent: z.record(z.string(), z.unknown()).optional(),
  temperature_sent: z.number().nullable().optional(),
  problem: z.string().nullable().optional(), // why it couldn't be played; null when it could
  prompt_tokens: z.number().optional(),
  completion_tokens: z.number().optional(),
  reasoning_tokens: z.number().nullable().optional(), // null: the provider reported no count (not a 0), from c6
  cost_usd: z.number().optional(),
});

const decision = z.object({
  turn: z.number(),
  role: z.string(),
  action: z.object({ kind: z.string(), target: z.string(), tera: z.boolean(), mega: z.boolean().optional() }),
  source: z.string(),
  thought: z.string(),
  // the hidden reasoning trace, when the provider returned one, is in reasoning/<match id>.json under this decision's
  // number (lib/data.ts reasoningTraces): kept out of the collection, which the build loads whole
  probabilities: z.record(z.string(), z.number()).nullable().optional(), // decision models: every option's probability
  note: z.string(),
  tokens: z.number(),
  latency_ms: z.number(),
  cost_usd: z.number().default(0),
  // turns that called a model: its tries, tokens, and the last try's finish reason, upstream and served model
  attempts: z.number().optional(),
  prompt_tokens: z.number().optional(),
  completion_tokens: z.number().optional(),
  reasoning_tokens: z.number().optional(),
  finish_reason: z.string().optional(),
  upstream: z.string().optional(),
  served_model: z.string().optional(),
  attempt_records: z.array(attemptRecord).optional(), // each try's own record (from c6)
});

export const matchSchema = z.object({
  id: z.string(),
  game: z.string(),
  format: z.string(),
  version: z.string().nullable(), // the ruleset version the game was played under
  date: z.string(),
  // rated; void (reason says why); excluded_rules / excluded_settings (recorded rules or a player's per-model
  // settings differ from the version's: published, not rated); retracted (the v0 pilot)
  status: z.enum(['rated', 'void', 'excluded_rules', 'excluded_settings', 'excluded_withdrawn', 'retracted']),
  reason: z.string().optional(),
  rules_hash: z.string(), // the rules the game recorded: rulesets.json maps the hash to them
  tags: z.array(z.string()),
  match_kind: z.enum(['own_team', 'mirror']).optional(), // recorded from c6
  players: z.array(player),
  winner_role: z.string().nullable(),
  turns: z.number(),
  duration_seconds: z.number(),
  void_reason: z.string().nullable(), // why it isn't rated (void or excluded); null when rated
  seed: z.string().optional(), // simulator games: with input_log, replays the game exactly
  input_log: z.array(z.string()).optional(),
  reasoning_traces: z.number(), // decisions with a hidden reasoning trace, in reasoning/<match id>.json
  log: z.array(z.string()),
  decisions: z.array(decision),
});

// A rating from one fit (c6 has two ladders and their mean): present only on boards that have that fit
// c6's thinking tag (thinking_tag.py): over a model's rated non-forced battle attempts, N attempts, H at or over the
// line, U with no count; per upstream the same; every attempt above the output cap listed. Provisional while the run
// has games left for the model
const tagFigures = { attempts: z.number(), at_or_over: z.number(), no_count: z.number(), share: z.number().nullable() };
const thinkingTag = z.object({
  state: z.enum(['not reported', 'too few turns', 'tagged', 'not tagged', 'insufficient telemetry']),
  line_tokens: z.number(), // the rule's line (c6: 6,144)
  ...tagFigures,
  note: z.string().optional(), // a local server: "server-side budget, usage not reported"
  asked: z.string().nullable(), // what its requests asked for: "4,096-token budget", "medium effort"
  upstreams: z.array(z.object({ upstream: z.string(), ...tagFigures })),
  above_cap: z.array(z.object({
    reasoning_tokens: z.number(), upstream: z.string(), finish_reason: z.string(),
    match_id: z.string().nullable(), turn: z.number().nullable(),
  })),
  provisional: z.boolean(),
});

const fitRating = z.object({
  rating: z.number().nullable(), ci_low: z.number().nullable(), ci_high: z.number().nullable(), games: z.number(),
  provisional: z.boolean().optional(),
});

// What a model did on one leaderboard: its rating, and the stats of its rated games there (no figure mixes boards)
const boardEntry = z.object({
  rating: z.number().nullable(),
  ci_low: z.number().nullable(),
  ci_high: z.number().nullable(),
  games: z.number(),
  wins: z.number(),
  losses: z.number(),
  draws: z.number(),
  win_rate: z.number(),
  provisional: z.boolean(),
  void_games: z.number(),
  excluded_count: z.number(), // its games left out for changed rules or settings
  repaired_draft_share: z.number().nullable(), // share of its drafts the referee repaired; null: no drafts
  withdrawn: z.string().nullable(), // c6 onward: DNF (fault rate) or incomplete (served model changed), with why
  // what its requests were set to under this board's version (stored rules and the registry's batch flag)
  settings: z.object({
    thinking_budget: z.number().nullable(), thinking_exception: z.union([z.string(), z.number()]).nullable(),
    max_output_tokens: z.number().nullable(), reasoning: z.string().nullable(),
    provider_routing: z.array(z.string()).nullable(), batch: z.boolean(),
    varied: z.boolean(), // its games recorded more than one setting: the most common is shown
  }),
  // thinking tokens per request as providers reported them; null when none reported any
  thinking: z.object({ requests: z.number(), median: z.number(), p90: z.number(), at_or_over_budget: z.number().nullable() }).nullable(),
  main: fitRating.optional(),
  mirror: fitRating.optional(),
  own_team: fitRating.optional(),
  games_own: z.number().optional(), // c6: rated own-team and mirror games
  games_mirror: z.number().optional(),
  // c6: both ladders refitted on language models' games alone (a check beside the combined fit)
  llm_only: z.object({ own_team: z.number().nullable(), mirror: z.number().nullable() }).optional(),
  thinking_tag: thinkingTag.optional(), // c6 onward: published beside the rating, feeds no rating
  // c6: the exploratory refit without the tagged models (/methods only, never on a board)
  untagged_refit: z.object({ own_team: z.number().nullable(), mirror: z.number().nullable(), main: z.number().nullable() }).optional(),
  // c6, description not a test: Own-Team minus Mirror (centred on the field), each draft's own-team W-L, and the
  // range of its Own-Team rating with each draft's games left out in turn
  own_minus_mirror: z.object({ value: z.number(), ci_low: z.number(), ci_high: z.number() }).optional(),
  drafts: z.array(z.object({ draft: z.number(), wins: z.number(), losses: z.number(), draws: z.number() })).optional(),
  leave_one_draft_out: z.array(z.number()).optional(),
  matches_played: z.number(),
  turns: z.number(),
  provider: z.string().nullable(),
  model: z.string().nullable(),
  quantization: z.string().nullable(), // a local model's format; 'provider-served' for API models; null for bots
  upstreams: z.array(z.object({ name: z.string(), share: z.number() })), // who served its requests, by share
  autopilot_rate: z.number(), // default moves: model_error_rate + infra_error_rate
  model_error_rate: z.number(), // invalid, unreadable or cut-off answers
  infra_error_rate: z.number(), // API errors, timeouts, harness errors
  second_try_rate: z.number(), // turns that needed a second try
  decision_sources: z.record(z.string(), z.number()),
  hallucinated_move_rate: z.number(),
  tokens_per_turn: z.number().nullable(),
  cost_usd: z.number().nullable(),
  cost_per_game_usd: z.number().nullable(), // as billed (batched games at their discount); null: never priced
  direct_cost_per_game_usd: z.number().nullable(), // games played without the batch discount only
  list_cost_per_game_usd: z.number().nullable(), // at the model's list prices (games recorded from c6)
  batched_games: z.number(),
  switch_rate: z.number(),
  signature_move: z.string().nullable(),
  most_used_pokemon: z.string().nullable(),
  median_tera_turn: z.number().nullable(),
  median_mega_turn: z.number().nullable(),
  gimmicks: z.array(z.string()), // 'tera' (Gen 9 OU) and/or 'mega' (Champions): what its games allowed
  longest_thought: z.string().nullable(),
  shortest_thought: z.string().nullable(),
  hallucinations: z.array(z.object({ action: z.string(), count: z.number() })),
});

// A model: who it is, its home board's figures at the top level (home_board: the main benchmark's board if it
// played there), and every board's under `boards`
export const modelSchema = boardEntry.extend({
  config_id: z.string(),
  display_name: z.string(),
  type: z.string(),
  role: z.string(),
  retired: z.boolean().default(false), // no longer played: off the leaderboards, its games still rated
  model_key: z.string().nullable(),
  weights: z.enum(['open', 'closed']).nullable().optional(),
  params_b: z.number().nullable().optional(), // total parameters (billions), when published
  released: z.string().nullable().optional(), // release date, YYYY-MM-DD (OpenRouter listing, Hugging Face, or snapshot)
  home_board: z.string().nullable(),
  price_tier: z.string().nullable(), // by cost per game in the main benchmark (meta.price_tiers)
  tier_cost_usd: z.number().nullable(),
  boards: z.record(z.string(), boardEntry),
});

// Teams the models built themselves from the format's rules (rotomarena teams draft), refereed by Showdown.
const member = z.object({
  species: z.string(), sprite: z.string().nullable(), item: z.string(), ability: z.string(), tera_type: z.string(),
  nature: z.string(), evs: z.record(z.string(), z.number()), moves: z.array(z.string()),
  smogon_teams: z.number(), // how many of Smogon's sample teams use this Pokémon
  fallback: z.boolean(), // put in by the referee (an empty or illegal slot), not picked by the model
  // what its item, ability, nature and each move do (Showdown's tooltip texts), for hover tips
  notes: z.object({ item: z.string(), ability: z.string(), nature: z.string(), moves: z.record(z.string(), z.string()) }).optional(),
});

export const draftSchema = z.object({
  config_id: z.string(), version: z.string(), format: z.string(), bench: z.string().nullable(),
  draft: z.number().default(1), drafts: z.number().default(1), // one of a model's drafts, in the order its games play them
  display_name: z.string(), model: z.string().nullable(), model_key: z.string().nullable(),
  prompt_version: z.string(), drafted_at: z.string(), legal: z.boolean(),
  repaired: z.boolean(), repairs: z.array(z.string()),
  picks: z.object({
    legal: z.boolean(), species: z.array(z.string()), repairs: z.array(z.string()),
    attempts: z.array(z.object({
      attempt: z.number(), problems: z.array(z.string()), error: z.string().nullable().optional(),
      pokemon: z.array(z.string()), thought: z.string().nullable().optional(), tokens: z.number(),
    })),
  }),
  thought: z.string().nullable(), team_text: z.string().nullable(), members: z.array(member),
  meta: z.object({ used: z.number(), of: z.number(), slots: z.number(), fallbacks: z.number(), sample_teams: z.number() }),
  attempts: z.array(z.object({
    attempt: z.number(), problems: z.array(z.string()), error: z.string().nullable().optional(),
    thought: z.string().nullable().optional(), team_text: z.string().nullable().optional(), tokens: z.number(),
    cost_usd: z.number(), finish_reason: z.string().nullable().optional(),
  })),
});
