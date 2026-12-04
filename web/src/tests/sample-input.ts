import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { crc32, deflateSync } from "node:zlib";
import { dummyFrequency, dummyStats, dummyUnit } from "./frequency-fixtures";

// A build input made of the dummy units, for the browser test and for the CI
// build, which has no analysis output to read. Nothing here comes from a song.

const PNG_SIGNATURE = Uint8Array.of(
  0x89,
  0x50,
  0x4e,
  0x47,
  0x0d,
  0x0a,
  0x1a,
  0x0a,
);
const WIDTH = 4;
const HEIGHT = 3;
const BYTES_PER_PIXEL = 3;
const RGB_COLOR_TYPE = 2;
const BIT_DEPTH = 8;

const uint32 = (value: number): Buffer => {
  const bytes = Buffer.alloc(4);
  bytes.writeUInt32BE(value);
  return bytes;
};

const chunk = (type: string, data: Buffer): Buffer => {
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  return Buffer.concat([uint32(data.length), body, uint32(crc32(body))]);
};

// A real, decodable PNG: the browser test checks that the image loads.
const solidPng = (): Buffer => {
  const header = Buffer.concat([
    uint32(WIDTH),
    uint32(HEIGHT),
    Uint8Array.of(BIT_DEPTH, RGB_COLOR_TYPE, 0, 0, 0),
  ]);
  // Each row starts with its filter type, 0 for none, then grey pixels.
  const row = Buffer.concat([
    Uint8Array.of(0),
    Buffer.alloc(WIDTH * BYTES_PER_PIXEL, 0x80),
  ]);
  const pixels = Buffer.concat(Array.from({ length: HEIGHT }, () => row));

  return Buffer.concat([
    PNG_SIGNATURE,
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(pixels)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
};

const songUnit = {
  unit: {
    ...dummyUnit,
    kind: "song" as const,
    id: "song-0123456789abcdef",
    name: "ダミー曲三",
  },
  words: [],
  stats: { ...dummyStats, songs: 0, tokens: 0, types: 0 },
};

const write = async (
  inputDir: string,
  relativePath: string,
  contents: string | Uint8Array,
): Promise<void> => {
  const file = path.join(inputDir, ...relativePath.split("/"));
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, contents);
};

/**
 * Writes a build input of two dummy units: one with a word cloud, one without.
 * @param {string} inputDir - The directory to write the input to.
 * @returns {Promise<void>} Resolves when the files are written.
 */
export const writeSampleInput = async (inputDir: string): Promise<void> => {
  for (const frequency of [dummyFrequency, songUnit]) {
    const { kind, id } = frequency.unit;
    await write(
      inputDir,
      `frequencies/${kind}/${id}.json`,
      JSON.stringify(frequency),
    );
  }
  await write(
    inputDir,
    `wordclouds/${dummyUnit.kind}/${dummyUnit.id}.png`,
    solidPng(),
  );
};
