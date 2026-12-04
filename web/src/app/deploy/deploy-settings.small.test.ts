import { describe, expect, test } from "vitest";
import { readDeploySettings } from "./deploy-settings";

const complete = {
  CLOUDFLARE_API_TOKEN: "dummy-token-value",
  CLOUDFLARE_ACCOUNT_ID: "0123456789abcdef0123456789abcdef",
  SLW_PAGES_PROJECT: "dummy-viewer",
  SLW_ACCESS_EMAIL: "owner@example.com",
};
const DEFAULT_API_BASE_URL = "https://api.cloudflare.com/client/v4";

describe("readDeploySettings", () => {
  test("reads the four settings and uses the Cloudflare API when no base URL is set", () => {
    expect(readDeploySettings(complete)).toStrictEqual({
      ok: true,
      settings: {
        token: "dummy-token-value",
        accountId: "0123456789abcdef0123456789abcdef",
        project: "dummy-viewer",
        email: "owner@example.com",
        apiBaseUrl: DEFAULT_API_BASE_URL,
      },
    });
  });

  test("uses CLOUDFLARE_API_BASE_URL when it is set", () => {
    const result = readDeploySettings({
      ...complete,
      CLOUDFLARE_API_BASE_URL: "http://127.0.0.1:8787/client/v4",
    });

    expect(result.ok && result.settings.apiBaseUrl).toBe(
      "http://127.0.0.1:8787/client/v4",
    );
  });

  test("uses the Cloudflare API when CLOUDFLARE_API_BASE_URL is empty", () => {
    const result = readDeploySettings({
      ...complete,
      CLOUDFLARE_API_BASE_URL: "",
    });

    expect(result.ok && result.settings.apiBaseUrl).toBe(DEFAULT_API_BASE_URL);
  });

  test.each(Object.keys(complete))("reports %s when it is unset", (name) => {
    const env = Object.fromEntries(
      Object.entries(complete).filter(([key]) => key !== name),
    );

    expect(readDeploySettings(env)).toStrictEqual({
      ok: false,
      missing: [name],
    });
  });

  test.each(Object.keys(complete))("reports %s when it is empty", (name) => {
    expect(readDeploySettings({ ...complete, [name]: "" })).toStrictEqual({
      ok: false,
      missing: [name],
    });
  });

  test("reports every missing setting, by name only", () => {
    expect(readDeploySettings({})).toStrictEqual({
      ok: false,
      missing: [
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "SLW_PAGES_PROJECT",
        "SLW_ACCESS_EMAIL",
      ],
    });
  });
});
