import { z } from "zod";

/** The kinds of aggregation unit the analysis writes (docs/design.md). */
export const UNIT_KINDS = [
  "song",
  "generation",
  "release",
  "year",
  "group",
] as const;

// `kind` and `id` become directory and file names of the output, so they are
// restricted to what the design allows rather than to "any string".
const ID_PATTERN = /^[a-z0-9-]+$/;

// Every object is strict: a key the design does not define would be a way for
// lyric text to reach a page, so it fails the build instead of being ignored.
const songSchema = z.strictObject({
  title: z.string(),
  credit: z.string(),
  release: z.string(),
});

const unitSchema = z.strictObject({
  kind: z.enum(UNIT_KINDS),
  id: z.string().regex(ID_PATTERN),
  name: z.string(),
  songs: z.array(songSchema),
});

const wordSchema = z.strictObject({
  word: z.string(),
  count: z.number(),
});

const statsSchema = z.strictObject({
  songs: z.number(),
  tokens: z.number(),
  types: z.number(),
  missing: z.number(),
});

const frequencySchema = z.strictObject({
  unit: unitSchema,
  words: z.array(wordSchema),
  stats: statsSchema,
});

/** A frequency JSON as the analysis writes it. */
export type Frequency = z.infer<typeof frequencySchema>;

/** The aggregation unit a frequency JSON describes. */
export type FrequencyUnit = Frequency["unit"];

/** One of the kinds of aggregation unit. */
export type UnitKind = (typeof UNIT_KINDS)[number];

/**
 * Checks a parsed frequency JSON against the design's shape.
 * @param {unknown} input - The value read from a frequency JSON file.
 * @returns {Frequency} The same data, typed.
 * @throws {z.ZodError} When a key or a type does not match the design.
 */
export const parseFrequency = (input: unknown): Frequency =>
  frequencySchema.parse(input);
