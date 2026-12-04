import { z } from "zod";

/** Whether the deploy may go ahead, and if not, why. */
export type GateResult = { closed: true } | { closed: false; reason: string };

interface AccessTarget {
  project: string;
  email: string;
}

const overridesSchema = z.union([
  z.array(z.unknown()),
  z.record(z.string(), z.unknown()),
]);

// Loose on purpose: Cloudflare adds fields to these objects over time, and
// only the ones read below matter. What is read is checked strictly.
const appSchema = z.object({
  type: z.string().optional(),
  domain: z.string().optional(),
  self_hosted_domains: z.array(z.string()).optional(),
  destinations: z
    .array(
      z.object({
        type: z.string().optional(),
        uri: z.string().optional(),
        overrides: overridesSchema.nullish(),
      }),
    )
    .optional(),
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
  /** Whether the destination carries overrides that change what Access does for it. */
  overridden: boolean;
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

const parseDestination = (
  raw: string,
  overridden: boolean,
): Destination | null => {
  const match = DESTINATION_PATTERN.exec(raw);
  if (match === null) return null;

  const [, host, path] = match;
  return { raw, host: host.toLowerCase(), path, overridden };
};

interface Entry {
  raw: string;
  overridden: boolean;
}

const plain = (values: readonly string[]): Entry[] =>
  values.map((raw) => ({ raw, overridden: false }));

// Any override at all counts: what one does cannot be verified, and the known
// ones (`behavior: "public"` on a path pattern) open the paths they match.
const hasOverrides = (
  overrides: z.infer<typeof overridesSchema> | null | undefined,
) =>
  overrides !== null &&
  overrides !== undefined &&
  (Array.isArray(overrides)
    ? overrides.length
    : Object.keys(overrides).length) > 0;

// Reads every entry, or gives null when one cannot be read: what it points at
// is then unknown.
const readEntries = (entries: readonly Entry[]): Destination[] | null => {
  const parsed = entries.map(({ raw, overridden }) =>
    parseDestination(raw, overridden),
  );
  return parsed.every((destination) => destination !== null) ? parsed : null;
};

interface AppDestinations {
  /** Every value the application lists, in any field: what it can reach. */
  reaching: Destination[];
  /** Only what Cloudflare applies: what it protects. */
  protecting: Destination[];
}

const destinationsOf = (app: AccessApp): AppDestinations | null => {
  const domain = app.domain === undefined ? [] : [app.domain];
  const listed = (app.destinations ?? []).flatMap(({ type, uri, overrides }) =>
    uri === undefined
      ? []
      : [
          {
            raw: uri,
            overridden: hasOverrides(overrides),
            isPublic: type === undefined || type === "public",
          },
        ],
  );

  // Cloudflare ignores `self_hosted_domains` when `destinations` is given, and
  // `domain` when either is. Reaching still counts every listed value, so that
  // a refusal can never be skipped by the field that happens to be ignored.
  const protectedBy =
    app.destinations === undefined
      ? plain(app.self_hosted_domains ?? domain)
      : listed.filter(({ isPublic }) => isPublic);

  const reaching = readEntries([
    ...plain(domain),
    ...plain(app.self_hosted_domains ?? []),
    ...listed,
  ]);
  const protecting = readEntries(protectedBy);
  return reaching === null || protecting === null
    ? null
    : { reaching, protecting };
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

interface ReadApp extends AppDestinations {
  app: AccessApp;
}

const refuse = (reason: string): GateResult => ({ closed: false, reason });

const readApps = (apps: readonly unknown[]): ReadApp[] | GateResult => {
  const read: ReadApp[] = [];
  for (const entry of apps) {
    const parsed = appSchema.safeParse(entry);
    if (!parsed.success)
      return refuse("an Access application could not be read");

    const destinations = destinationsOf(parsed.data);
    if (destinations === null) {
      return refuse("an Access application destination could not be read");
    }
    read.push({ app: parsed.data, ...destinations });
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
  for (const { app, reaching } of read) {
    const reached = reaching.find((destination) =>
      reachesProject(destination, pagesHost),
    );
    if (reached === undefined) continue;

    if (app.type !== SELF_HOSTED) {
      return refuse(
        `an Access application of another type points at ${reached.raw}`,
      );
    }
    const overridden = reaching.find(
      (destination) =>
        destination.overridden && reachesProject(destination, pagesHost),
    );
    if (overridden !== undefined) {
      return refuse(
        `an Access destination ${overridden.raw} has overrides that cannot be checked`,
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
    if (!read.some(({ protecting }) => coversHost(protecting, host))) {
      return refuse(`no Access application protects ${host}`);
    }
  }

  return { closed: true };
};
