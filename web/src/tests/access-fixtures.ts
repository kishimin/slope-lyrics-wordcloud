// Cloudflare Access data in the shape of the "List Access applications"
// answer. The names, the address and the token are invented.

export const OWNER = "owner@example.com";
export const OTHER = "someone@example.com";
export const PROJECT = "dummy-viewer";
export const PRODUCTION = `${PROJECT}.pages.dev`;
export const PREVIEW = `*.${PROJECT}.pages.dev`;
export const ACCOUNT = "0123456789abcdef0123456789abcdef";
export const TOKEN = "dummy-token-value";

/** An include rule that names one email address. */
export const emailRule = (address: string) => ({ email: { email: address } });

export const EVERYONE = { everyone: {} };

/** An Access policy as the API embeds it in an application. */
export const policy = (
  decision = "allow",
  include: unknown[] = [emailRule(OWNER)],
) => ({
  id: "00000000-0000-4000-8000-000000000001",
  name: "Dummy policy",
  decision,
  include,
  exclude: [],
  require: [],
  precedence: 1,
});

/** A self-hosted Access application protecting the hosts. */
export const app = (hosts: string[], policies: unknown[] = [policy()]) => ({
  id: "00000000-0000-4000-8000-000000000002",
  name: `Dummy application for ${hosts.join(" ")}`,
  type: "self_hosted",
  domain: hosts[0],
  self_hosted_domains: hosts,
  destinations: hosts.map((uri) => ({ type: "public", uri })),
  policies,
});
