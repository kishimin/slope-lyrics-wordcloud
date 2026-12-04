import type { Frequency, UnitKind } from "../../schemas/frequency.schema";

export const SITE_TITLE = "歌詞ワードクラウド";

/** Shown instead of the image when a unit has no word cloud. */
export const NO_WORDS_TEXT = "表示する語がありません";

/** The headings the index gives to the kinds of unit (docs/design.md). */
export const KIND_LABELS: Record<UnitKind, string> = {
  song: "曲",
  generation: "期",
  release: "作品",
  year: "年",
  group: "グループ",
};

/** The stats of a unit, in the order a page shows them, with their names. */
export const STAT_LABELS: readonly {
  key: keyof Frequency["stats"];
  label: string;
}[] = [
  { key: "songs", label: "曲数" },
  { key: "tokens", label: "延べ語数" },
  { key: "types", label: "異なり語数" },
  { key: "missing", label: "未取得曲数" },
];

export const TABLE_HEADINGS = {
  rank: "順位",
  word: "語",
  count: "頻度",
} as const;

export const SECTION_HEADINGS = {
  wordcloud: "ワードクラウド",
  words: "上位語",
  stats: "統計",
} as const;

export const BACK_TO_INDEX_TEXT = "一覧へ戻る";
