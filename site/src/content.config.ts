// Data comes from `rotomarena export-site` (src/data). The site renders it; it never computes ratings.
// The schemas live in lib/schemas.ts, where scripts/check-data.mts also reads them.
import { defineCollection } from 'astro:content';
import { file, glob } from 'astro/loaders';
import { z } from 'astro/zod';
import { draftSchema, matchSchema, modelSchema } from './lib/schemas';

const models = defineCollection({
  loader: file('src/data/models.json', {
    parser: (text) => JSON.parse(text).map((m: { config_id: string }) => ({ id: m.config_id, ...m })),
  }),
  schema: modelSchema,
});

const matches = defineCollection({ loader: glob({ pattern: '*.json', base: './src/data/matches' }), schema: matchSchema });
const retracted = defineCollection({ loader: glob({ pattern: '*.json', base: './src/data/retracted' }), schema: matchSchema });

const drafts = defineCollection({
  loader: file('src/data/drafts.json', {
    parser: (text) => JSON.parse(text).map((d: { config_id: string; version: string; draft?: number }) => ({ id: `${d.version}-${d.config_id}-${d.draft ?? 1}`, ...d })),
  }),
  schema: draftSchema,
});

// Hand-written explanations shown on a model's page, one Markdown file per config id (src/content/about).
const about = defineCollection({
  loader: glob({ pattern: '*.md', base: './src/content/about' }),
  schema: z.object({ title: z.string() }),
});

export const collections = { models, matches, retracted, about, drafts };
