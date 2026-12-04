// Inline, so that a page needs no second request and reads the same without
// JavaScript. It avoids characters that React escapes inside <style> text.
export const PAGE_STYLE = `
body { font-family: sans-serif; line-height: 1.6; margin: 0; }
main { max-width: 48rem; margin: 0 auto; padding: 1rem; }
img { max-width: 100%; height: auto; }
table { border-collapse: collapse; }
th, td { border: 1px solid #888; padding: 0.25rem 0.75rem; text-align: left; }
dt { font-weight: bold; }
dd { margin: 0 0 0.5rem 0; }
`;
