import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import Demand from "../src/pages/builder/Demand";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { get: vi.fn() }, qs: (params: Record<string, string>) => `?${new URLSearchParams(params)}` }));
vi.mock("../src/shell/AppShell", () => ({ AppShell: ({ children }: any) => <main>{children}</main>,
  PageTitle: ({ children, title }: any) => <header>{title}{children}</header> }));
vi.mock("../src/pages/builder/components/DemandMap", () => ({ DemandMap: ({ points }: any) =>
  <div data-testid="map-points">{JSON.stringify(points)}</div> }));
const count = { min: 10, max: 19, label: "10–19" };
const empty = { interest: null, searches: null, saves: null, enquiries: null, visits: null };
const base = { market: "bangalore", markets: [{ slug: "bangalore", label: "Bengaluru" }], source: "measured",
  sample_available: false, minimum_buyers: 10, totals: empty, areas: [],
  period: { start: "2026-10-29", end_exclusive: "2026-11-28", timezone: "UTC" }, note: "Measured buyer activity" };
beforeEach(() => { vi.mocked(http.get).mockResolvedValue(structuredClone(base)); });
afterEach(() => { cleanup(); vi.clearAllMocks(); });
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Demand /></QueryClientProvider>);
}
it("lets the server choose the populated demo default while keeping measured selectable", async () => {
  vi.mocked(http.get).mockImplementation(async (url: string) => ({ ...base, sample_available: true,
    source: url.includes("source=measured") ? "measured" : "sample",
    areas: url.includes("source=measured") ? [] : [{ slug: "a", name: "Hebbal", lat: 13, lon: 77,
      counts: { ...empty, interest: count } }] }));
  show();
  expect((await screen.findByTestId("map-points")).textContent).toContain("Sample");
  expect(http.get).toHaveBeenCalledWith(expect.stringContaining("source="));
  expect((screen.getByLabelText("Demand source") as HTMLSelectElement).value).toBe("sample");
  fireEvent.change(screen.getByLabelText("Demand source"), { target: { value: "measured" } });
  await screen.findByText(/No publishable/);
  expect(screen.queryByTestId("map-points")).toBeNull();
});
it("keeps an empty measured market truthful without automatic sample fallback", async () => {
  show();
  await screen.findByText(/No publishable/);
  expect(screen.queryByTestId("map-points")).toBeNull();
  expect(screen.queryByLabelText("Demand source")).toBeNull();
  expect(screen.getAllByText("Not published").length).toBe(5);
  expect(screen.getByText(/Minimum group size: 10/)).toBeTruthy();
});
it("uses count ranges and omits suppressed metrics from map points", async () => {
  vi.mocked(http.get).mockResolvedValue({ ...base, totals: { ...empty, interest: count, searches: count },
    areas: [{ slug: "a", name: "Hebbal", lat: 13, lon: 77, counts: { ...empty, interest: count, searches: count } }] });
  show();
  const map = await screen.findByTestId("map-points");
  expect(map.textContent).toContain("10–19 buyers");
  expect(map.textContent).toContain("Measured");
  fireEvent.change(screen.getByLabelText("Demand metric"), { target: { value: "visits" } });
  await screen.findByText(/No publishable visit requests/);
  expect(screen.queryByTestId("map-points")).toBeNull();
});
it("labels samples only after an explicit preview selection", async () => {
  vi.mocked(http.get).mockImplementation(async (url: string) => ({ ...base, sample_available: true,
    source: url.includes("source=sample") ? "sample" : "measured" }));
  show();
  fireEvent.change(await screen.findByLabelText("Demand source"), { target: { value: "sample" } });
  await waitFor(() => expect(http.get).toHaveBeenLastCalledWith(expect.stringContaining("source=sample")));
  expect((await screen.findAllByText("Sample")).length).toBeGreaterThan(0);
});
it("shows the isolated validation results as sample demand", async () => {
  vi.mocked(http.get).mockImplementation(async (url: string) => ({ ...base, sample_available: true, validation_available: true,
    ...(url.includes("source=validation") ? { source: "sample", validation_fixture: true,
      synthetic_buyers: 71, validation_as_of: "2026-12-07", validation_cases: [{ slug: "a", name: "Hebbal",
        scenario: "Repeated actions must not inflate counts", expected: empty, actual: empty, passed: true }] } : {}) }));
  show();
  fireEvent.change(await screen.findByLabelText("Demand source"), { target: { value: "validation" } });
  await screen.findByText("T100 validation results");
  expect(screen.getByText(/71 synthetic buyers/)).toBeTruthy();
  expect(screen.getByText("Pass")).toBeTruthy();
  expect(screen.getAllByText("Sample").length).toBeGreaterThan(0);
  expect((screen.getByLabelText("Demand source") as HTMLSelectElement).value).toBe("validation");
  expect(http.get).toHaveBeenLastCalledWith(expect.stringContaining("source=validation"));
});
