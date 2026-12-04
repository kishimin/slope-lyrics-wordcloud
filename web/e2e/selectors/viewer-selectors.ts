const escapeRegExp = (text: string): string =>
  text.replaceAll(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`);

/** Matches an accessible name that is exactly the given text. */
export const exactName = (text: string): RegExp =>
  new RegExp(`^${escapeRegExp(text)}$`);

/** The accessible name of a unit's word cloud image ends with this. */
export const WORDCLOUD_NAME = /ワードクラウド$/;

/** The text a unit without a word cloud shows instead of the image. */
export const NO_WORDS_TEXT = /表示する語がありません/;
