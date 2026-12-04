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
  domain: z.string().optional(),
  self_hosted_domains: z.array(z.string()).optional(),
  destinations: z.array(z.object({ uri: z.string().optional() })).optional(),
  policies: z.unknown(),
});
type AccessApp = z.infer<typeof appSchema>;

const policySchema = z.object({
  decision: z.string(),
  include: z.array(z.unknown()),
});

// A rule that names one email address and nothing else. `.strict` so that a
// rule holding the address together with another kind of rule is refused.
const emailRuleSchema = z.strictObject({
  email: z.strictObject({ email: z.string() }),
});

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const coversHost = (app: AccessApp, host: string): boolean =>
  app.domain === host ||
  (app.self_hosted_domains ?? []).includes(host) ||
  (app.destinations ?? []).some(({ uri }) => uri === host);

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

/**
 * Decides from the Access applications of an account whether both Pages hosts
 * are open to the owner and nobody else. The answer is "closed" only when it
 * can be shown; anything unclear keeps the deploy from going ahead.
 * @param {readonly unknown[]} apps - The `result` of "List Access applications".
 * @param {AccessTarget} target - The Pages project and the one address allowed in.
 * @returns {GateResult} Closed, or the reason it is not.
 */
export const evaluateAccessApps = (
  apps: readonly unknown[],
  { project, email }: AccessTarget,
): GateResult => {
  const parsedApps: AccessApp[] = [];
  for (const entry of apps.filter(isRecord)) {
    const parsed = appSchema.safeParse(entry);
    if (!parsed.success) {
      return {
        closed: false,
        reason: "an Access application could not be read",
      };
    }
    parsedApps.push(parsed.data);
  }

  for (const host of [`${project}.pages.dev`, `*.${project}.pages.dev`]) {
    const covering = parsedApps.filter((app) => coversHost(app, host));
    if (covering.length === 0) {
      return {
        closed: false,
        reason: `no Access application protects ${host}`,
      };
    }
    // Every application that covers the host counts: one that lets others in
    // opens the host however many others are closed.
    if (!covering.every((app) => protectsOnlyForEmail(app, email))) {
      return {
        closed: false,
        reason: `an Access policy for ${host} does not allow only SLW_ACCESS_EMAIL`,
      };
    }
  }

  return { closed: true };
};
