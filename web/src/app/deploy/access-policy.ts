import { z } from "zod";

/** Whether the deploy may go ahead, and if not, why. */
export type GateResult = { closed: true } | { closed: false; reason: string };

interface AccessTarget {
  project: string;
  email: string;
}

// Loose on purpose: Cloudflare adds fields to these objects over time, and
// only the ones read below matter. What is read is checked strictly.
const appSchema = z.object({
  type: z.string().optional(),
  domain: z.string().optional(),
  self_hosted_domains: z.array(z.string()).optional(),
  destinations: z.array(z.object({ uri: z.string().optional() })).optional(),
  policies: z.unknown(),
});
type AccessApp = z.infer<typeof appSchema>;

interface Destination {
  /** The value as Cloudflare gave it, for the reasons the gate reports. */
  raw: string;
  /** The host in lower case; a wildcard keeps its leading `*.`. */
  host: string;
  /** What follows the host (a path, a query or a fragment); empty when there is none. */
  path: string;
}

const policySchema = z.object({
  decision: z.string(),
  include: z.array(z.unknown()),
});

// A rule that names one email address and nothing else. `.strict` so that a
// rule holding the address together with another kind of rule is refused.
const emailRuleSchema = z.strictObject({
  email: z.strictObject({ email: z.string() }),
});

const SELF_HOSTED = "self_hosted";

// An optional scheme, a host, an optional port, then a path, query or
// fragment. A host holds labels of letters, digits, `-`, `_` and `*`.
const DESTINATION_PATTERN =
  /^(?:[a-z][a-z0-9+.-]*:\/\/)?([a-z0-9_*-]+(?:\.[a-z0-9_*-]+)*)(?::\d+)?([/?#].*|)$/i;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const parseDestination = (raw: string): Destination | null => {
  const match = DESTINATION_PATTERN.exec(raw);
  if (match === null) return null;

  const [, host, path] = match;
  return { raw, host: host.toLowerCase(), path };
};

const destinationValues = (app: AccessApp): string[] => [
  ...(app.domain === undefined ? [] : [app.domain]),
  ...(app.self_hosted_domains ?? []),
  ...(app.destinations ?? []).flatMap(({ uri }) =>
    uri === undefined ? [] : [uri],
  ),
];

// Reads every destination of an application, or gives null when one cannot be
// read: what it points at is then unknown.
const destinationsOf = (app: AccessApp): Destination[] | null => {
  const parsed = destinationValues(app).map(parseDestination);
  return parsed.every((destination) => destination !== null) ? parsed : null;
};

// The Pages host itself or anything below it, on any path. Access gives
// precedence to the most specific application, so one on a subdomain or on a
// path decides for what it covers whatever the application for the host says.
const reachesProject = ({ host }: Destination, pagesHost: string): boolean =>
  host === pagesHost || host.endsWith(`.${pagesHost}`);

// Only a destination that names no path protects the whole host.
const coversHost = (destinations: readonly Destination[], host: string) =>
  destinations.some(
    (destination) =>
      destination.host === host &&
      (destination.path === "" || destination.path === "/"),
  );

const allowsOnlyEmail = (policy: unknown, email: string): boolean => {
  const parsed = policySchema.safeParse(policy);
  if (!parsed.success) return false;

  const { decision, include } = parsed.data;
  const [rule] = include;
  const emailRule = emailRuleSchema.safeParse(rule);
  return (
    decision === "allow" &&
    include.length === 1 &&
    emailRule.success &&
    emailRule.data.email.email === email
  );
};

const protectsOnlyForEmail = (app: AccessApp, email: string): boolean => {
  const policies = z.array(z.unknown()).min(1).safeParse(app.policies);
  return (
    policies.success &&
    policies.data.every((policy) => allowsOnlyEmail(policy, email))
  );
};

interface ReadApp {
  app: AccessApp;
  destinations: Destination[];
}

const refuse = (reason: string): GateResult => ({ closed: false, reason });

const readApps = (apps: readonly unknown[]): ReadApp[] | GateResult => {
  const read: ReadApp[] = [];
  for (const entry of apps.filter(isRecord)) {
    const parsed = appSchema.safeParse(entry);
    if (!parsed.success)
      return refuse("an Access application could not be read");

    const destinations = destinationsOf(parsed.data);
    if (destinations === null) {
      return refuse("an Access application destination could not be read");
    }
    read.push({ app: parsed.data, destinations });
  }
  return read;
};

/**
 * Decides from the Access applications of an account whether the Pages host
 * and everything below it are open to the owner and nobody else. The answer is
 * "closed" only when it can be shown; anything unclear keeps the deploy from
 * going ahead.
 * @param {readonly unknown[]} apps - The `result` of "List Access applications".
 * @param {AccessTarget} target - The Pages project and the one address allowed in.
 * @returns {GateResult} Closed, or the reason it is not.
 */
export const evaluateAccessApps = (
  apps: readonly unknown[],
  { project, email }: AccessTarget,
): GateResult => {
  const read = readApps(apps);
  if (!Array.isArray(read)) return read;

  const pagesHost = `${project}.pages.dev`.toLowerCase();

  // Every application that reaches the host or anything below it counts: one
  // that lets others in opens what it covers however many others are closed.
  for (const { app, destinations } of read) {
    const reached = destinations.find((destination) =>
      reachesProject(destination, pagesHost),
    );
    if (reached === undefined) continue;

    if (app.type !== SELF_HOSTED) {
      return refuse(
        `an Access application of another type points at ${reached.raw}`,
      );
    }
    if (!protectsOnlyForEmail(app, email)) {
      return refuse(
        `an Access policy for ${reached.raw} does not allow only SLW_ACCESS_EMAIL`,
      );
    }
  }

  // Both hosts must have an application of their own: without one, what the
  // others say about paths and subdomains leaves the host itself open.
  for (const host of [pagesHost, `*.${pagesHost}`]) {
    if (!read.some(({ destinations }) => coversHost(destinations, host))) {
      return refuse(`no Access application protects ${host}`);
    }
  }

  return { closed: true };
};
