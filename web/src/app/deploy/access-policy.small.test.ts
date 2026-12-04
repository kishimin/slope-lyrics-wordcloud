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

// Access gives precedence to the most specific application, so one that sits
// on a path or on a subdomain of the Pages host decides for what it covers.
const opensEveryone = (...hosts: string[]) =>
  app(hosts, [policy("bypass", [EVERYONE])]);

const policyReason = (host: string) =>
  `an Access policy for ${host} does not allow only SLW_ACCESS_EMAIL`;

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
      "a host that only ends like the project's host",
      [
        ...closedToOwner(),
        app([`other-${PRODUCTION}`], [policy("allow", [EVERYONE])]),
      ],
    ],
    [
      "applications that name the hosts only as domain",
      [
        { type: "self_hosted", domain: PRODUCTION, policies: [policy()] },
        { type: "self_hosted", domain: PREVIEW, policies: [policy()] },
      ],
    ],
    [
      "applications that name the hosts only as self-hosted domains",
      [
        {
          type: "self_hosted",
          self_hosted_domains: [PRODUCTION],
          policies: [policy()],
        },
        {
          type: "self_hosted",
          self_hosted_domains: [PREVIEW],
          policies: [policy()],
        },
      ],
    ],
    [
      "applications that name the hosts only as destinations",
      [
        {
          type: "self_hosted",
          destinations: [{ uri: PRODUCTION }],
          policies: [policy()],
        },
        {
          type: "self_hosted",
          destinations: [{ uri: PREVIEW }],
          policies: [policy()],
        },
      ],
    ],
    [
      "several policies that each allow only the owner",
      withProductionPolicies(policy(), policy()),
    ],
    [
      "an application on a path of the host that allows only the owner",
      [...closedToOwner(), app([`${PRODUCTION}/units`])],
    ],
    [
      "an application on a subdomain that allows only the owner",
      [...closedToOwner(), app([`abc123.${PRODUCTION}`])],
    ],
    [
      "a destination written with a scheme and a path",
      [app([`https://${PRODUCTION}/`]), app([`https://${PREVIEW}/`])],
    ],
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

  test.each([
    [
      "a bypass on a path of the production host",
      [...closedToOwner(), opensEveryone(`${PRODUCTION}/units`)],
      policyReason(`${PRODUCTION}/units`),
    ],
    [
      "a bypass on a path of the preview host",
      [...closedToOwner(), opensEveryone(`${PREVIEW}/units`)],
      policyReason(`${PREVIEW}/units`),
    ],
    [
      "a bypass on a subdomain",
      [...closedToOwner(), opensEveryone(`abc123.${PRODUCTION}`)],
      policyReason(`abc123.${PRODUCTION}`),
    ],
    [
      "a bypass on a path of a subdomain",
      [...closedToOwner(), opensEveryone(`abc123.${PRODUCTION}/units`)],
      policyReason(`abc123.${PRODUCTION}/units`),
    ],
    [
      "a bypass on a wildcard below a subdomain",
      [...closedToOwner(), opensEveryone(`*.abc123.${PRODUCTION}`)],
      policyReason(`*.abc123.${PRODUCTION}`),
    ],
    [
      "a bypass whose destination carries a scheme",
      [...closedToOwner(), opensEveryone(`https://${PRODUCTION}/units`)],
      policyReason(`https://${PRODUCTION}/units`),
    ],
    [
      "a bypass that names the host in uppercase",
      [...closedToOwner(), opensEveryone(`ABC123.${PRODUCTION.toUpperCase()}`)],
      policyReason(`ABC123.${PRODUCTION.toUpperCase()}`),
    ],
  ])("refuses %s and names where", (_case, apps, reason) => {
    expect(evaluateAccessApps(apps, target)).toStrictEqual({
      closed: false,
      reason,
    });
  });

  test.each([
    [
      "an application of another type for the production host",
      [...closedToOwner(), { ...app([PRODUCTION]), type: "saas" }],
      PRODUCTION,
    ],
    [
      "an application of another type that is the only one for the host",
      [{ ...app([PRODUCTION]), type: "bookmark" }, app([PREVIEW])],
      PRODUCTION,
    ],
    [
      "an application of another type on a subdomain",
      [...closedToOwner(), { ...app([`abc123.${PRODUCTION}`]), type: "ssh" }],
      `abc123.${PRODUCTION}`,
    ],
    [
      "an application without a type",
      [...closedToOwner(), { ...app([PRODUCTION]), type: undefined }],
      PRODUCTION,
    ],
  ])("refuses %s", (_case, apps, host) => {
    expect(evaluateAccessApps(apps, target)).toStrictEqual({
      closed: false,
      reason: `an Access application of another type points at ${host}`,
    });
  });

  test.each([
    ["an empty destination", ""],
    ["a destination with a space", "abc 123.example.com"],
    ["a destination that is only a path", "/units"],
    ["a destination with a port that is not a number", "example.com:port"],
  ])("refuses %s of an unrelated application", (_case, destination) => {
    const apps = [...closedToOwner(), app([destination])];

    expect(evaluateAccessApps(apps, target)).toStrictEqual({
      closed: false,
      reason: "an Access application destination could not be read",
    });
  });

  test("says which host is not protected", () => {
    const result = evaluateAccessApps([app([PRODUCTION])], target);

    expect(result).toStrictEqual({
      closed: false,
      reason: `no Access application protects ${PREVIEW}`,
    });
  });

  test("says that no application protects the production host when there is none", () => {
    expect(evaluateAccessApps([], target)).toStrictEqual({
      closed: false,
      reason: `no Access application protects ${PRODUCTION}`,
    });
  });

  test("says which host has a policy that lets in more than the owner", () => {
    const result = evaluateAccessApps(withPreviewInclude(EVERYONE), target);

    expect(result).toStrictEqual({
      closed: false,
      reason: policyReason(PREVIEW),
    });
  });

  test("says when an application could not be read", () => {
    const result = evaluateAccessApps(
      [...closedToOwner(), { policies: [], domain: 1 }],
      target,
    );

    expect(result).toStrictEqual({
      closed: false,
      reason: "an Access application could not be read",
    });
  });

  test.each([
    ["null", null],
    ["text", "text"],
  ])(
    "refuses an entry that is %s instead of an application",
    (_case, entry) => {
      const result = evaluateAccessApps([entry, ...closedToOwner()], target);

      expect(result).toStrictEqual({
        closed: false,
        reason: "an Access application could not be read",
      });
    },
  );

  // A destination override can make the paths it matches public whatever the
  // application's policy says, and what an override does cannot be verified.
  test.each([
    ["a path of the production host", PRODUCTION],
    ["a subdomain", `abc123.${PRODUCTION}`],
  ])("refuses an override on %s and names the destination", (_case, host) => {
    const overridden = {
      ...app([host]),
      destinations: [
        {
          type: "public",
          uri: host,
          overrides: [{ behavior: "public", path_pattern: "/units/*" }],
        },
      ],
    };

    expect(
      evaluateAccessApps([...closedToOwner(), overridden], target),
    ).toStrictEqual({
      closed: false,
      reason: `an Access destination ${host} has overrides that cannot be checked`,
    });
  });

  test("accepts a destination whose overrides are empty", () => {
    const apps = [
      {
        ...app([PRODUCTION]),
        destinations: [{ type: "public", uri: PRODUCTION, overrides: [] }],
      },
      app([PREVIEW]),
    ];

    expect(evaluateAccessApps(apps, target)).toStrictEqual({ closed: true });
  });

  // Cloudflare ignores self_hosted_domains when destinations are given, so
  // the hosts named only by the legacy field are not protected.
  test("does not count a host that only the legacy domains name as protected", () => {
    const apps = [
      {
        type: "self_hosted",
        domain: PRODUCTION,
        self_hosted_domains: [PRODUCTION, PREVIEW],
        destinations: [{ type: "public", uri: PRODUCTION }],
        policies: [policy()],
      },
    ];

    expect(evaluateAccessApps(apps, target)).toStrictEqual({
      closed: false,
      reason: `no Access application protects ${PREVIEW}`,
    });
  });
});
