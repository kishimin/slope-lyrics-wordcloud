import type { FrequencyUnit } from "../schemas/frequency.schema";

type UnitAddress = Pick<FrequencyUnit, "kind" | "id">;

/** The site-relative path of a unit's page, as written under the output. */
export const unitPageFile = ({ kind, id }: UnitAddress): string =>
  `units/${kind}/${id}.html`;

/** The site-relative path of a unit's word cloud, as written under the output. */
export const wordcloudFile = ({ kind, id }: UnitAddress): string =>
  `wordclouds/${kind}/${id}.png`;

/** The site-relative path of the index page. */
export const INDEX_FILE = "index.html";

// A unit page sits two directories below the output root (units/<kind>/), so
// it reaches the word cloud through a relative path. Relative links keep
// working under any base path, which an absolute one would not.
const UNIT_PAGE_DEPTH_PREFIX = "../../";

/** The path from a unit's page to the unit's word cloud. */
export const wordcloudFileFromUnitPage = (unit: UnitAddress): string =>
  `${UNIT_PAGE_DEPTH_PREFIX}${wordcloudFile(unit)}`;
