import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SearchBox } from "../src/ui/SearchBox";
import { api } from "../src/api";
import { http } from "../src/lib/http";
const { viewer } = vi.hoisted(() => ({ viewer: { user: { id: 3, role: "buyer" } as { id: number; role: string } | null } }));
vi.mock("../src/lib/auth", () => ({ useAuth: () => viewer }));
vi.mock("../src/lib/http", () => ({ http: { post: vi.fn() } }));

vi.mock("../src/api", () => ({ api: { search: vi.fn() } }));
const whitefield = { id: "bangalore-whitefield", kind: "locality" as const, name: "Whitefield", hint: "Bengaluru", lat: 12.99, lon: 77.75 };
const hebbal = { ...whitefield, id: "bangalore-hebbal", name: "Hebbal" };
let client: QueryClient;
beforeEach(() => {
  vi.resetAllMocks();
  viewer.user = { id: 3, role: "buyer" };
  vi.mocked(http.post).mockResolvedValue({ recorded: true });
  client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  vi.mocked(api.search).mockResolvedValue([whitefield, hebbal]);
});
afterEach(() => { cleanup(); client.clear(); });
function show() {
  const picked = vi.fn();
  render(<QueryClientProvider client={client}><SearchBox onPick={picked} /></QueryClientProvider>);
  return { picked, input: screen.getByRole("combobox", { name: "Search the map" }) };
}

it("shows locality suggestions and passes the selected map destination", async () => {
  const { input, picked } = show();
  fireEvent.change(input, { target: { value: "white" } });
  const option = await screen.findByRole("option", { name: /Whitefield/ });
  expect(api.search).toHaveBeenCalledWith("white");
  expect(http.post).not.toHaveBeenCalled();
  fireEvent.mouseDown(option);
  expect(http.post).toHaveBeenCalledWith("/api/me/demand/selection", { kind: "locality", id: "bangalore-whitefield" });
  expect(picked).toHaveBeenCalledWith(whitefield);
  expect(screen.queryByRole("listbox")).toBeNull();
});

it("records keyboard project selections without blocking map navigation", async () => {
  vi.mocked(api.search).mockResolvedValue([{ ...whitefield, id: "listing-55", kind: "project", name: "Test Project" }]);
  vi.mocked(http.post).mockRejectedValue(new Error("Telemetry unavailable"));
  const { input, picked } = show();
  fireEvent.change(input, { target: { value: "test" } });
  await screen.findByRole("option", { name: /Test Project/ });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(http.post).toHaveBeenCalledWith("/api/me/demand/selection", { kind: "project", id: "listing-55" });
  expect(picked).toHaveBeenCalled();
});

it("does not record anonymous or builder selections", async () => {
  viewer.user = { id: 1, role: "builder" };
  const { input, picked } = show();
  fireEvent.change(input, { target: { value: "white" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: /Whitefield/ }));
  expect(picked).toHaveBeenCalled();
  expect(http.post).not.toHaveBeenCalled();
});

it("supports arrow and enter selection", async () => {
  const { input, picked } = show();
  fireEvent.change(input, { target: { value: "he" } });
  await screen.findByRole("option", { name: /Hebbal/ });
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(picked).toHaveBeenCalledWith(hebbal);
});

it("reports a service error and allows retry instead of claiming no matches", async () => {
  vi.mocked(api.search).mockRejectedValue(new Error("Service unavailable"));
  const { input } = show();
  fireEvent.change(input, { target: { value: "white" } });
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText(/Nothing matches/)).toBeNull();
  vi.mocked(api.search).mockResolvedValue([whitefield]);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("option", { name: /Whitefield/ })).toBeTruthy();
});

it("shows a genuine empty state when the search succeeds without matches", async () => {
  vi.mocked(api.search).mockResolvedValue([]);
  const { input, picked } = show();
  fireEvent.change(input, { target: { value: "unknownplace" } });
  expect(await screen.findByText(/Nothing matches "unknownplace"/)).toBeTruthy();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(picked).not.toHaveBeenCalled();
});
