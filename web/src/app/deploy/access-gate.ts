import { z } from "zod";
import { evaluateAccessApps } from "./access-policy";
import type { GateResult } from "./access-policy";
import type { DeploySettings } from "./deploy-settings";

/** The part of `fetch` the gate uses, so that tests can stand in for it. */
export type FetchLike = (
  url: string,
  init: { headers: Record<string, string> },
) => Promise<Response>;

const PER_PAGE = 50;
// A bound on what a misbehaving API can make the gate read.
const MAX_PAGES = 100;

// `total_pages` is required: an answer that does not say how many pages there
// are cannot show that the first one was the whole list.
const answerSchema = z.object({
  success: z.literal(true),
  result: z.array(z.unknown()),
  result_info: z.object({ total_pages: z.number() }),
});

type PageResult =
  | { ok: true; apps: unknown[]; totalPages: number }
  | { ok: false; reason: string };

const pageUrl = (settings: DeploySettings, page: number): string => {
  const baseUrl = settings.apiBaseUrl.replace(/\/+$/, "");
  const query = `page=${String(page)}&per_page=${String(PER_PAGE)}`;
  return `${baseUrl}/accounts/${settings.accountId}/access/apps?${query}`;
};

// None of the reasons below carries the token, a header or the body of an
// answer: they end up on a terminal and in CI logs.
const readPage = async (
  settings: DeploySettings,
  fetchLike: FetchLike,
  page: number,
): Promise<PageResult> => {
  const response = await fetchLike(pageUrl(settings, page), {
    headers: { Authorization: `Bearer ${settings.token}` },
  }).catch(() => null);
  if (response === null) {
    return { ok: false, reason: "the Cloudflare API could not be reached" };
  }
  if (!response.ok) {
    return {
      ok: false,
      reason: `the Cloudflare API answered HTTP ${String(response.status)}`,
    };
  }

  const body: unknown = await response.json().catch(() => undefined);
  const answer = answerSchema.safeParse(body);
  if (!answer.success) {
    return {
      ok: false,
      reason: "the Cloudflare API did not answer with a list of applications",
    };
  }
  return {
    ok: true,
    apps: answer.data.result,
    totalPages: answer.data.result_info.total_pages,
  };
};

const collectApps = async (
  settings: DeploySettings,
  fetchLike: FetchLike,
  page: number,
  collected: readonly unknown[],
): Promise<PageResult> => {
  const result = await readPage(settings, fetchLike, page);
  if (!result.ok) return result;
  if (result.totalPages > MAX_PAGES) {
    return {
      ok: false,
      reason: "there are too many Access applications to read",
    };
  }

  const apps = [...collected, ...result.apps];
  return page < result.totalPages
    ? collectApps(settings, fetchLike, page + 1, apps)
    : { ok: true, apps, totalPages: result.totalPages };
};

/**
 * Reads the account's Access applications and decides whether the deploy may
 * go ahead. Closed is the default: any failure keeps the gate shut.
 * @param {DeploySettings} settings - The deploy settings.
 * @param {FetchLike} fetchLike - Makes the request; `fetch` in production.
 * @returns {Promise<GateResult>} Closed, or the reason it is not.
 */
export const checkAccessGate = async (
  settings: DeploySettings,
  fetchLike: FetchLike,
): Promise<GateResult> => {
  const result = await collectApps(settings, fetchLike, 1, []);
  if (!result.ok) return { closed: false, reason: result.reason };

  return evaluateAccessApps(result.apps, {
    project: settings.project,
    email: settings.email,
  });
};
