import { afterEach, beforeEach, expect, it, vi } from "vitest";
let http: typeof import("../src/lib/http").http;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
beforeEach(async () => { vi.resetModules(); http = (await import("../src/lib/http")).http; });
afterEach(() => { vi.unstubAllGlobals(); });
it("renews with a separate refresh request and retries concurrent protected requests once", async () => {
  let renewed = false;
  const fetcher = vi.fn(async (path: string) => {
    if (path === "/api/me") return json({ user: null, can_refresh: true });
    if (path === "/api/auth/refresh") { renewed = true; return json({ user: { id: 3 } }); }
    return renewed ? json({ value: "Own saved work" }) : json({ error: "Sign in" }, 401);
  });
  const lock = vi.fn(async (_name: string, action: () => Promise<boolean>) => action());
  vi.stubGlobal("navigator", { locks: { request: lock } });
  vi.stubGlobal("fetch", fetcher);
  const replies = await Promise.all([http.get("/api/me/favourites"), http.get("/api/me/requests")]);
  expect(replies).toEqual([{ value: "Own saved work" }, { value: "Own saved work" }]);
  expect(fetcher.mock.calls.filter(([path]) => path === "/api/auth/refresh")).toHaveLength(1);
  expect(lock).toHaveBeenCalledOnce();
});
it("ends the browser session when refresh is rejected and does not replay the protected call", async () => {
  const onEnd = vi.fn();
  window.addEventListener("propclue:session-ended", onEnd);
  const fetcher = vi.fn(async (path: string) => path === "/api/me" ? json({ user: null }) : json({ error: "Sign in" }, 401));
  vi.stubGlobal("fetch", fetcher);
  await expect(http.get("/api/me/requests")).rejects.toMatchObject({ status: 401 });
  expect(onEnd).toHaveBeenCalledOnce();
  expect(fetcher.mock.calls.filter(([path]) => path === "/api/me/requests")).toHaveLength(1);
  window.removeEventListener("propclue:session-ended", onEnd);
});
it("can restore an expired access cookie on a fresh page load using the refresh cookie", async () => {
  let renewed = false;
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    if (path === "/api/auth/refresh") { renewed = true; return json({ user: { id: 3 } }); }
    return json({ user: renewed ? { id: 3 } : null, can_refresh: !renewed });
  }));
  await expect(http.get("/api/me")).resolves.toMatchObject({ user: { id: 3 } });
});
it("never converts failed password sign-in or permission errors into a refresh", async () => {
  const fetcher = vi.fn(async () => json({ error: "Denied" }, 403));
  vi.stubGlobal("fetch", fetcher);
  await expect(http.post("/api/auth/signin", { password: "wrong" })).rejects.toMatchObject({ status: 403 });
  await expect(http.get("/api/builder/leads")).rejects.toMatchObject({ status: 403 });
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("does not silently replay a write after renewal or a possible account change", async () => {
  const fetcher = vi.fn(async (path: string) => {
    if (path === "/api/me") return json({ user: null });
    if (path === "/api/auth/refresh") return json({ user: { id: 3 } });
    return json({ error: "Sign in" }, 401);
  });
  vi.stubGlobal("fetch", fetcher);
  await expect(http.post("/api/listings/55/requests", { message: "Private enquiry" })).rejects.toMatchObject({ status: 409 });
  expect(fetcher.mock.calls.filter(([path]) => path === "/api/listings/55/requests")).toHaveLength(1);
});
