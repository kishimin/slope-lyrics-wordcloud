import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { IndexPage } from "../../features/viewer/components/IndexPage";
import { UnitPage } from "../../features/viewer/components/UnitPage";
import {
  INDEX_FILE,
  unitPageFile,
  wordcloudFileFromUnitPage,
} from "../../lib/site-paths";
import type { UnitSource } from "./read-site-input";

/** A page of the site: where it is written and what it holds. */
export interface SiteFile {
  /** The path below the output directory, with `/`. */
  file: string;
  html: string;
}

const DOCTYPE = "<!DOCTYPE html>";

const toDocument = (page: ReactElement): string =>
  `${DOCTYPE}${renderToStaticMarkup(page)}`;

/**
 * Renders the index and the page of every unit to HTML.
 * @param {readonly UnitSource[]} units - The units of the build input.
 * @returns {SiteFile[]} The index first, then one page per unit in the input's order.
 */
export const renderSite = (units: readonly UnitSource[]): SiteFile[] => [
  {
    file: INDEX_FILE,
    html: toDocument(
      <IndexPage units={units.map(({ frequency }) => frequency.unit)} />,
    ),
  },
  ...units.map(({ frequency, wordcloudFile }) => ({
    file: unitPageFile(frequency.unit),
    html: toDocument(
      <UnitPage
        frequency={frequency}
        wordcloudSrc={
          wordcloudFile === null
            ? null
            : wordcloudFileFromUnitPage(frequency.unit)
        }
      />,
    ),
  })),
];
