/** What `deploy` needs to know, all of it from the environment. */
export interface DeploySettings {
  token: string;
  accountId: string;
  project: string;
  email: string;
  apiBaseUrl: string;
}

/** The settings, or the names of the ones that are missing. */
export type DeploySettingsResult =
  { ok: true; settings: DeploySettings } | { ok: false; missing: string[] };

const DEFAULT_API_BASE_URL = "https://api.cloudflare.com/client/v4";

// In the order the design lists them, which is the order a missing one is
// reported in. Only the names are ever reported, never the values.
const REQUIRED_NAMES = [
  "CLOUDFLARE_API_TOKEN",
  "CLOUDFLARE_ACCOUNT_ID",
  "SLW_PAGES_PROJECT",
  "SLW_ACCESS_EMAIL",
];

const valueOf = (
  env: Readonly<Record<string, string | undefined>>,
  name: string,
): string | undefined => {
  const value = env[name];
  // An empty value counts as unset, as the design says.
  return value === undefined || value === "" ? undefined : value;
};

/**
 * Reads the deploy settings from the environment.
 * @param {Readonly<Record<string, string | undefined>>} env - The environment of the process.
 * @returns {DeploySettingsResult} The settings, or the names of those that are unset or empty.
 */
export const readDeploySettings = (
  env: Readonly<Record<string, string | undefined>>,
): DeploySettingsResult => {
  const token = valueOf(env, "CLOUDFLARE_API_TOKEN");
  const accountId = valueOf(env, "CLOUDFLARE_ACCOUNT_ID");
  const project = valueOf(env, "SLW_PAGES_PROJECT");
  const email = valueOf(env, "SLW_ACCESS_EMAIL");

  if (
    token === undefined ||
    accountId === undefined ||
    project === undefined ||
    email === undefined
  ) {
    return {
      ok: false,
      missing: REQUIRED_NAMES.filter(
        (name) => valueOf(env, name) === undefined,
      ),
    };
  }

  return {
    ok: true,
    settings: {
      token,
      accountId,
      project,
      email,
      apiBaseUrl:
        valueOf(env, "CLOUDFLARE_API_BASE_URL") ?? DEFAULT_API_BASE_URL,
    },
  };
};
