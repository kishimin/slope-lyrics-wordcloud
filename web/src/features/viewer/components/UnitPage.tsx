import type { Frequency } from "../../../schemas/frequency.schema";
import { PageDocument } from "./PageDocument";
import { UnitContent } from "./UnitContent";

interface UnitPageProps {
  frequency: Frequency;
  /** The image's address from the page, or null when the unit has no word cloud. */
  wordcloudSrc: string | null;
}

/** The page of one unit: the document around what the unit shows. */
export const UnitPage = ({ frequency, wordcloudSrc }: UnitPageProps) => (
  <PageDocument title={frequency.unit.name}>
    <UnitContent frequency={frequency} wordcloudSrc={wordcloudSrc} />
  </PageDocument>
);
