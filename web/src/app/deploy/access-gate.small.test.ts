import { describe, expect, test } from "vitest";
import {
  ACCOUNT,
  EVERYONE,
  OWNER,
  PREVIEW,
  PRODUCTION,
  PROJECT,
  TOKEN,
  app,
  policy,
} from "../../tests/access-fixtures";
import { checkAccessGate } from "./access-gate";
import type { FetchLike } from "./access-gate";

const API_BASE_URL = "http://127.0.0.1:8787/client/v4";
const settings = {
  token: TOKEN,
  accountId: ACCOUNT,
  project: PROJECT,
  email: OWNER,
  apiBaseUrl: API_BASE_URL,
};

interface Call {
  url: string;
  headers: Record<string, string>;
}

const onePage = { success: true, result_info: { page: 1, total_pages: 1 } };

const answer = (result: unknown, extra: Record<string, unknown> = onePage) =>
  new Response(JSON.stringify({ result, ...extra }));

const failure = (status: number) =>
  new Response(JSON.stringify({ result: [], success: true }), { status });

const stub = (...responses: Response[]) => {
  const calls: Call[] = [];
  const fetchLike: FetchLike = (url, init) => {
    calls.push({ url, headers: init.headers });
    const next = responses.at(calls.length - 1);
    return next === undefined
      ? Promise.reject(new Error("no more answers"))
      : Promise.resolve(next);
  };
  return { fetchLike, calls };
};

const requestedPage = (call: Call | undefined): string | null =>
  call === undefined ? null : new URL(call.url).searchParams.get("page");

const closedToOwner = () => [app([PRODUCTION]), app([PREVIEW])];

describe("checkAccessGate", () => {
  test("asks the account's Access applications with the token as a bearer token", async () => {
    const { fetchLike, calls } = stub(answer(closedToOwner()));

    await checkAccessGate(settings, fetchLike);

    expect(calls).toHaveLength(1);
    expect(
      calls[0]?.url.startsWith(
        `${API_BASE_URL}/accounts/${ACCOUNT}/access/apps`,
      ),
    ).toBe(true);
    expect(calls[0]?.headers).toMatchObject({
      Authorization: `Bearer ${TOKEN}`,
    });
  });

  test("is closed when both hosts are protected for the owner only", async () => {
    const { fetchLike } = stub(answer(closedToOwner()));

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: true,
    });
  });

  test("reads every page of the applications, asking for each page in turn", async () => {
    const { fetchLike, calls } = stub(
      answer([app([PRODUCTION])], {
        success: true,
        result_info: { page: 1, total_pages: 2 },
      }),
      answer([app([PREVIEW])], {
        success: true,
        result_info: { page: 2, total_pages: 2 },
      }),
    );

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: true,
    });
    expect(calls.map(requestedPage)).toStrictEqual(["1", "2"]);
  });

  test("sees an application that only the second page lists", async () => {
    const { fetchLike } = stub(
      answer(closedToOwner(), {
        success: true,
        result_info: { page: 1, total_pages: 2 },
      }),
      answer([app([`abc123.${PRODUCTION}`], [policy("bypass", [EVERYONE])])], {
        success: true,
        result_info: { page: 2, total_pages: 2 },
      }),
    );

    // The reason names the second page's application, so a failed second read
    // cannot pass for paging that works.
    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: false,
      reason: `an Access policy for abc123.${PRODUCTION} does not allow only SLW_ACCESS_EMAIL`,
    });
  });

  test("refuses without reading further when there are too many pages", async () => {
    const { fetchLike, calls } = stub(
      answer(closedToOwner(), {
        success: true,
        result_info: { page: 1, total_pages: 101 },
      }),
    );

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: false,
      reason: "there are too many Access applications to read",
    });
    expect(calls).toHaveLength(1);
  });

  test("refuses when a policy lets in more than the owner", async () => {
    const { fetchLike } = stub(
      answer([
        app([PRODUCTION], [policy("allow", [EVERYONE])]),
        app([PREVIEW]),
      ]),
    );

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: false,
      reason: `an Access policy for ${PRODUCTION} does not allow only SLW_ACCESS_EMAIL`,
    });
  });

  test.each([
    [
      "answers with status 500",
      failure(500),
      "the Cloudflare API answered HTTP 500",
    ],
    [
      "answers with status 403",
      failure(403),
      "the Cloudflare API answered HTTP 403",
    ],
    [
      "answers with something that is not JSON",
      new Response("<html>"),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "reports success: false",
      answer(closedToOwner(), { ...onePage, success: false }),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "does not report success",
      answer(closedToOwner(), { result_info: onePage.result_info }),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "reports success as a string",
      answer(closedToOwner(), { ...onePage, success: "true" }),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "lists applications that are not a list",
      answer("none"),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "does not say how many pages there are",
      answer(closedToOwner(), { success: true }),
      "the Cloudflare API did not answer with a list of applications",
    ],
    [
      "does not give the number of pages as a number",
      answer(closedToOwner(), {
        success: true,
        result_info: { page: 1, total_pages: "1" },
      }),
      "the Cloudflare API did not answer with a list of applications",
    ],
  ])("refuses when the API %s", async (_case, response, reason) => {
    const { fetchLike } = stub(response);

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: false,
      reason,
    });
  });

  test("refuses when the API cannot be reached", async () => {
    const { fetchLike } = stub();

    expect(await checkAccessGate(settings, fetchLike)).toStrictEqual({
      closed: false,
      reason: "the Cloudflare API could not be reached",
    });
  });

  test("never repeats the token in the reason it gives", async () => {
    const failures = await Promise.all([
      checkAccessGate(settings, stub(failure(403)).fetchLike),
      checkAccessGate(settings, stub().fetchLike),
      checkAccessGate(settings, stub(new Response("not json")).fetchLike),
    ]);

    expect(JSON.stringify(failures)).not.toContain(TOKEN);
  });
});
