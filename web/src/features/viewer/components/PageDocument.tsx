import type { ReactNode } from "react";
import { PAGE_STYLE } from "../styles";

interface PageDocumentProps {
  title: string;
  children: ReactNode;
}

/** The HTML document every page of the site shares. */
export const PageDocument = ({ title, children }: PageDocumentProps) => (
  <html lang={"ja"}>
    <head>
      <meta charSet={"utf-8"} />
      <meta name={"viewport"} content={"width=device-width, initial-scale=1"} />
      <title>{title}</title>
      <style>{PAGE_STYLE}</style>
    </head>
    <body>
      <main>{children}</main>
    </body>
  </html>
);
