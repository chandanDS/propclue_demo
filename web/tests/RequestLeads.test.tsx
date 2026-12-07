import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import Leads from "../src/pages/builder/Leads";
import Enquiries from "../src/pages/builder/Enquiries";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), post: vi.fn() }, qs: () => "" }));
vi.mock("../src/shell/AppShell", () => ({ AppShell: ({ children }: any) => <main>{children}</main>,
  PageTitle: ({ title, children }: any) => <header>{title}{children}</header> }));
let client: QueryClient;
beforeEach(() => { vi.clearAllMocks(); client = new QueryClient({ defaultOptions: { queries: { retry: false } } }); });
afterEach(() => { cleanup(); client.clear(); });
function show(view: React.ReactNode, path = "/builder/leads") {
  render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={client}>{view}</QueryClientProvider></MemoryRouter>);
}

it("shows a site visit for a new project in Leads and links to its authoritative request", async () => {
  vi.mocked(http.get).mockResolvedValue({ builder: { id: 5, name: "Evergreen Properties" }, cities: ["Bengaluru"], city: "Bengaluru",
    items: [{ id: -9, request_id: 9, request_url: "/builder?request=9", buyer_name: "Test Visitor", locality: "Hebbal",
      project: "Dummy project A", budget: "Not provided", configuration: "Not provided", timeline: "Not provided",
      status: "Site visit requested", source: "Buyer site visit request", sample: false, next_action: "Confirm the visit",
      last_activity: "2026-12-07T07:00:00", visit_when: "Tue 08 Dec, morning", history: [] }],
    metrics: { workflow: 1, first_response_hours: null, visits: 0, bookings: 0, closed: 0, contacted: 0, contacted_to_visit: 0, visited: 0, visit_to_booking: 0 },
    options: { statuses: [], actions: [] } });
  show(<Leads />);
  expect(await screen.findByText("Dummy project A")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Open request" }).getAttribute("href")).toBe("/builder?request=9");
  fireEvent.change(screen.getByLabelText("Work queue"), { target: { value: "visit" } });
  expect(screen.getByText("Test Visitor")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Work this lead" })).toBeNull();
});

it("opens the selected request on the enquiry board and can return to all requests", async () => {
  const item = (id: number, name: string) => ({ id, kind: "visit", kind_label: "Site visit", status: "Requested", status_label: "Requested",
    column: "New", contact_name: name, project_name: "Dummy project A", locality: "Hebbal", phone: "Not shared", email: "Not shared",
    sample: false, age: "now", steps_done: 1, steps_total: 5, events: [], next: null, can_close: false });
  vi.mocked(http.get).mockResolvedValue({ builder: { name: "Evergreen Properties" }, demo_mode: false,
    items: [item(9, "Selected Visitor"), item(10, "Another Visitor")], columns: ["New"],
    metrics: { waiting: 2, upcoming: 0, in_progress: 0, won: 0, win_rate: null }, options: {} });
  show(<Enquiries />, "/builder?request=9");
  expect(await screen.findByText("Selected Visitor")).toBeTruthy();
  expect(screen.queryByText("Another Visitor")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show all requests" }));
  expect(await screen.findByText("Another Visitor")).toBeTruthy();
});
