import { describe, expect, test } from "vitest";
import {
  EVERYONE,
  OTHER,
  OWNER,
  PREVIEW,
  PRODUCTION,
  PROJECT,
  app,
  emailRule,
  policy,
} from "../../tests/access-fixtures";
import { evaluateAccessApps } from "./access-policy";

const target = { project: PROJECT, email: OWNER };

const closedToOwner = () => [app([PRODUCTION]), app([PREVIEW])];

const withProductionPolicies = (...policies: unknown[]) => [
  app([PRODUCTION], policies),
  app([PREVIEW]),
];

const withPreviewInclude = (...include: unknown[]) => [
  app([PRODUCTION]),
  app([PREVIEW], [policy("allow", include)]),
];

describe("evaluateAccessApps", () => {
  test.each([
    ["one application per host", closedToOwner()],
    ["one application for both hosts", [app([PRODUCTION, PREVIEW])]],
    [
      "an unrelated application that lets everyone in",
      [
        ...closedToOwner(),
        app(["other.example.com"], [policy("allow", [EVERYONE])]),
      ],
    ],
    [
      "applications that name the hosts only as domain",
      [
        { domain: PRODUCTION, policies: [policy()] },
        { domain: PREVIEW, policies: [policy()] },
      ],
    ],
    [
      "applications that name the hosts only as self-hosted domains",
      [
        { self_hosted_domains: [PRODUCTION], policies: [policy()] },
        { self_hosted_domains: [PREVIEW], policies: [policy()] },
      ],
    ],
    [
      "applications that name the hosts only as destinations",
      [
        { destinations: [{ uri: PRODUCTION }], policies: [policy()] },
        { destinations: [{ uri: PREVIEW }], policies: [policy()] },
      ],
    ],
    [
      "several policies that each allow only the owner",
      withProductionPolicies(policy(), policy()),
    ],
    ["entries that are not applications", [null, "text", ...closedToOwner()]],
  ])("accepts %s", (_case, apps) => {
    expect(evaluateAccessApps(apps, target)).toStrictEqual({ closed: true });
  });

  test.each([
    ["no application", []],
    ["an application for the production host only", [app([PRODUCTION])]],
    ["an application for the preview host only", [app([PREVIEW])]],
    [
      "an application for a host that only resembles the production host",
      [app([`www.${PRODUCTION}`]), app([PREVIEW])],
    ],
    [
      "an application that protects a path of the production host only",
      [app([`${PRODUCTION}/private`]), app([PREVIEW])],
    ],
    ["a bypass decision", withProductionPolicies(policy("bypass"))],
    ["a deny decision", withProductionPolicies(policy("deny"))],
    ["a non_identity decision", withProductionPolicies(policy("non_identity"))],
    [
      "a second policy that bypasses everyone",
      withProductionPolicies(policy(), policy("bypass", [EVERYONE])),
    ],
    ["everyone", withPreviewInclude(EVERYONE)],
    ["the owner and everyone", withPreviewInclude(emailRule(OWNER), EVERYONE)],
    [
      "an email domain",
      withPreviewInclude({ email_domain: { domain: "example.com" } }),
    ],
    ["another email address", withPreviewInclude(emailRule(OTHER))],
    [
      "the owner and another email address",
      withPreviewInclude(emailRule(OWNER), emailRule(OTHER)),
    ],
    ["an IP range", withPreviewInclude({ ip: { ip: "192.0.2.0/24" } })],
    ["a country", withPreviewInclude({ geo: { country_code: "JP" } })],
    [
      "a group",
      withPreviewInclude({
        group: { id: "00000000-0000-4000-8000-000000000003" },
      }),
    ],
    [
      "a rule that holds the owner's email and another kind of rule",
      withPreviewInclude({ ...emailRule(OWNER), ip: { ip: "192.0.2.0/24" } }),
    ],
    ["no one to include", withPreviewInclude()],
    ["a policy without a decision", withProductionPolicies({ include: [] })],
    ["no policy", withProductionPolicies()],
    [
      "policies that are not a list",
      [{ ...app([PRODUCTION]), policies: "allow" }, app([PREVIEW])],
    ],
    [
      "a second application for the same host that lets everyone in",
      [...closedToOwner(), app([PRODUCTION], [policy("allow", [EVERYONE])])],
    ],
  ])("refuses %s", (_case, apps) => {
    expect(evaluateAccessApps(apps, target)).toMatchObject({ closed: false });
  });

  test("says which host is not protected", () => {
    const result = evaluateAccessApps([app([PRODUCTION])], target);

    expect(result).toStrictEqual({
      closed: false,
      reason: `no Access application protects ${PREVIEW}`,
    });
  });

  test("says which host has a policy that lets in more than the owner", () => {
    const result = evaluateAccessApps(withPreviewInclude(EVERYONE), target);

    expect(result).toStrictEqual({
      closed: false,
      reason: `an Access policy for ${PREVIEW} does not allow only SLW_ACCESS_EMAIL`,
    });
  });
});
