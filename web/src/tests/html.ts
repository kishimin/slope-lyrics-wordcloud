// Small readers for the HTML the pages render. They look at what a reader of
// the page sees (text, links, images, table rows), not at the markup around it.

const TAG = /<[^>]*>/g;
const STYLE_BLOCK = /<style[^>]*>.*?<\/style>/gs;

const decodeEntities = (text: string): string =>
  text
    .replaceAll("&lt;", "<")
    .replaceAll("&gt;", ">")
    .replaceAll("&quot;", '"')
    .replaceAll("&#x27;", "'")
    .replaceAll("&amp;", "&");

/** Returns the text nodes of a page, trimmed, without the empty ones. */
export const textNodes = (html: string): string[] =>
  html
    .replaceAll(STYLE_BLOCK, "")
    .split(TAG)
    .map((node) => decodeEntities(node).trim())
    .filter((node) => node !== "");

/** Returns the `src` of every image on a page. */
export const imageSources = (html: string): string[] =>
  [...html.matchAll(/<img\b[^>]*\bsrc="([^"]*)"/g)].map(([, src]) =>
    decodeEntities(src),
  );

/** Returns the target and the text of every link on a page. */
export const links = (html: string): { href: string; text: string }[] =>
  [...html.matchAll(/<a\b[^>]*\bhref="([^"]*)"[^>]*>(.*?)<\/a>/gs)].map(
    ([, href, inner]) => ({
      href: decodeEntities(href),
      text: textNodes(inner).join(""),
    }),
  );

/** Returns the text of the cells of every table row that holds data cells. */
export const dataRows = (html: string): string[][] =>
  [...html.matchAll(/<tr\b[^>]*>(.*?)<\/tr>/gs)]
    .map(([, row]) =>
      [...row.matchAll(/<td\b[^>]*>(.*?)<\/td>/gs)].map(([, cell]) =>
        textNodes(cell).join(""),
      ),
    )
    .filter((cells) => cells.length > 0);

/** Returns the text of every heading of the given level. */
export const headings = (html: string, level: number): string[] => {
  const tag = `h${String(level)}`;
  const heading = new RegExp(`<${tag}\\b[^>]*>(.*?)</${tag}>`, "gs");

  return [...html.matchAll(heading)].map(([, inner]) =>
    textNodes(inner).join(""),
  );
};
