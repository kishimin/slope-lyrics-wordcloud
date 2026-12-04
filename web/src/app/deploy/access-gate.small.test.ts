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

const answer = (
  result: unknown,
  extra: Record<string, unknown> = { success: true },
  status = 200,
) => new Response(JSON.stringify({ result, ...extra }), { status });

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

  test("reads every page of the applications", async () => {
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
    expect(calls).toHaveLength(2);
  });

  test("refuses when a policy lets in more than the owner", async () => {
    const { fetchLike } = stub(
      answer([
        app([PRODUCTION], [policy("allow", [EVERYONE])]),
        app([PREVIEW]),
      ]),
    );

    expect(await checkAccessGate(settings, fetchLike)).toMatchObject({
      closed: false,
    });
  });

  test.each([
    ["answers with status 500", answer(closedToOwner(), {}, 500)],
    [
      "answers with status 403",
      answer(closedToOwner(), { success: true }, 403),
    ],
    ["answers with something that is not JSON", new Response("<html>")],
    ["reports success: false", answer(closedToOwner(), { success: false })],
    ["does not report success", answer(closedToOwner(), {})],
    [
      "reports success as a string",
      answer(closedToOwner(), { success: "true" }),
    ],
    ["lists applications that are not a list", answer("none")],
  ])("refuses when the API %s", async (_case, response) => {
    const { fetchLike } = stub(response);

    expect(await checkAccessGate(settings, fetchLike)).toMatchObject({
      closed: false,
    });
  });

  test("refuses when the API cannot be reached", async () => {
    const { fetchLike } = stub();

    expect(await checkAccessGate(settings, fetchLike)).toMatchObject({
      closed: false,
    });
  });

  test("never repeats the token in the reason it gives", async () => {
    const failures = await Promise.all([
      checkAccessGate(settings, stub(answer([], {}, 403)).fetchLike),
      checkAccessGate(settings, stub().fetchLike),
      checkAccessGate(settings, stub(new Response("not json")).fetchLike),
    ]);

    expect(JSON.stringify(failures)).not.toContain(TOKEN);
  });
});
