import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "../src/lib/auth";
import { http } from "../src/lib/http";
vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), post: vi.fn() } }));
class Channel {
  static all: Channel[] = [];
  onmessage: ((event: { data: string }) => void) | null = null;
  postMessage = vi.fn(); close = vi.fn();
  constructor() { Channel.all.push(this); }
}
const user = { id: 3, name: "Buyer", email: "buyer@private.test", role: "buyer", city: "Bengaluru", builder: null, profile: null };
let client: QueryClient;
beforeEach(() => {
  Channel.all = []; vi.stubGlobal("BroadcastChannel", Channel);
  vi.mocked(http.get).mockResolvedValue({ user });
  vi.mocked(http.post).mockResolvedValue({ ok: true });
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});
afterEach(() => { cleanup(); client.clear(); localStorage.clear(); vi.unstubAllGlobals(); });
function Status() {
  const { user, signOut } = useAuth();
  return <div>{user ? "Private saved home" : "Visitor"}<button onClick={() => void signOut()}>Sign out</button></div>;
}
function show() {
  render(<QueryClientProvider client={client}><AuthProvider><Status /></AuthProvider></QueryClientProvider>);
}
it("clears saved caches and local data in every tab on sign-out", async () => {
  show(); await screen.findByText("Private saved home");
  client.setQueryData(["requests"], ["Private enquiry"]);
  localStorage.setItem("pc.compare", "private"); localStorage.setItem("unrelated", "keep");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByText("Visitor");
  expect(client.getQueryData(["requests"])).toBeUndefined();
  expect(localStorage.getItem("pc.compare")).toBeNull();
  expect(localStorage.getItem("unrelated")).toBe("keep");
  expect(Channel.all[0].postMessage).toHaveBeenCalledWith("signed-out");
});
it("does not let a late in-flight account response restore a signed-out identity", async () => {
  show(); await screen.findByText("Private saved home");
  let resolve!: (value: unknown) => void;
  vi.mocked(http.get).mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  const pending = client.fetchQuery({ queryKey: ["me"], queryFn: () => http.get("/api/me"), staleTime: 0 }).catch(() => {});
  await waitFor(() => expect(resolve).toBeTypeOf("function"));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByText("Visitor");
  await act(async () => { resolve({ user }); await pending; });
  expect(screen.queryByText("Private saved home")).toBeNull();
});
it("reacts to another tab signing out without keeping cached saved work", async () => {
  show(); await screen.findByText("Private saved home");
  client.setQueryData(["favourites"], ["Private home"]);
  act(() => Channel.all[0].onmessage?.({ data: "signed-out" }));
  await screen.findByText("Visitor");
  expect(client.getQueryData(["favourites"])).toBeUndefined();
});
it("hides private content at the access deadline while secure renewal is pending", async () => {
  let resolve!: (value: unknown) => void;
  vi.mocked(http.get).mockResolvedValueOnce({ user: { ...user, session_expires_at: new Date(Date.now() + 350).toISOString() } })
    .mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  show(); await screen.findByText("Private saved home");
  client.setQueryData(["requests"], ["Private enquiry"]);
  await screen.findByRole("status");
  expect(screen.queryByText("Private saved home")).toBeNull();
  expect(client.getQueryData(["requests"])).toBeUndefined();
  await act(async () => resolve({ user: null }));
  await screen.findByText("Visitor");
});
