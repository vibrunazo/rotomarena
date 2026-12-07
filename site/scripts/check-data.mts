// Checks the exported data against the site's schemas: every file parses, and no exported key is dropped on the
// way (Zod drops keys a schema doesn't declare without an error, so a passing build doesn't show it).
//   node scripts/check-data.mts [data dir]      (default: src/data)
// Exits 1 and lists the problems if anything would be lost or doesn't parse.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { draftSchema, matchSchema, modelSchema } from '../src/lib/schemas.ts';

const dir = process.argv[2] ?? 'src/data';
const problems: string[] = [];

/** Paths of keys present in `input` but missing from `output` (what parsing dropped), at any depth. */
function dropped(input: unknown, output: unknown, path: string, out: string[]): void {
  if (Array.isArray(input) && Array.isArray(output)) {
    input.forEach((v, i) => dropped(v, output[i], `${path}[${i}]`, out));
  } else if (input && typeof input === 'object' && output && typeof output === 'object') {
    for (const [k, v] of Object.entries(input)) {
      if (!(k in (output as object))) out.push(`${path}.${k}`);
      else dropped(v, (output as Record<string, unknown>)[k], `${path}.${k}`, out);
    }
  }
}

function check(label: string, schema: { safeParse: (x: unknown) => any }, value: unknown): void {
  const parsed = schema.safeParse(value);
  if (!parsed.success) {
    problems.push(`${label}: ${parsed.error.issues.slice(0, 3).map((i: any) => `${i.path.join('.')}: ${i.message}`).join('; ')}`);
    return;
  }
  const lost: string[] = [];
  dropped(value, parsed.data, label, lost);
  // a key dropped in one file is dropped in every file like it: report each path once, without its array indexes
  for (const p of new Set(lost.map((p) => p.replace(/\[\d+\]/g, '[]')))) problems.push(`dropped: ${p}`);
}

const read = (f: string) => JSON.parse(readFileSync(join(dir, f), 'utf-8'));
const models = read('models.json') as Record<string, unknown>[];
models.forEach((m) => check(`models.json:${m.config_id}`, modelSchema, m));
(read('drafts.json') as Record<string, unknown>[]).forEach((d, i) => check(`drafts.json[${i}]`, draftSchema, d));
let files = 0;
for (const sub of ['matches', 'retracted'].filter((sub) => existsSync(join(dir, sub)))) {
  for (const f of readdirSync(join(dir, sub)).filter((f) => f.endsWith('.json'))) {
    check(`${sub}/${f}`, matchSchema, read(join(sub, f)));
    files++;
  }
}

// The two-ladder ratings (c6) are on no board yet: a board entry carrying them must keep all three
if (models.length) {
  const fit = { rating: 1600, ci_low: 1500, ci_high: 1700, games: 42, provisional: false };
  const boards = models[0].boards as Record<string, Record<string, unknown>>;
  const [id, entry] = Object.entries(boards)[0] ?? [];
  if (id) {
    const withFits = { ...models[0], boards: { [id]: { ...entry, main: fit, mirror: fit, own_team: fit } } };
    const parsed = modelSchema.parse(withFits) as any;
    for (const k of ['main', 'mirror', 'own_team']) {
      if (parsed.boards[id][k]?.rating !== 1600) problems.push(`the ${k} rating does not survive the model schema`);
    }
  }
}

const unique = [...new Set(problems)];
if (unique.length) {
  console.error(`${unique.length} problem(s) in ${dir}:`);
  for (const p of unique.slice(0, 40)) console.error(`  ${p}`);
  process.exit(1);
}
console.log(`${dir}: ${models.length} models and ${files} match files parse, and no exported key is dropped`);
