import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import ListingReviews from "../src/pages/admin/ListingReviews";
import Portfolio from "../src/pages/builder/Portfolio";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, qs: () => "" }));
vi.mock("../src/shell/AppShell", () => ({ AppShell: ({ children }: any) => <main>{children}</main>,
  PageTitle: ({ title, children, actions }: any) => <header>{title}{children}{actions}</header> }));
vi.mock("../src/pages/builder/components/ListingEditor", () => ({ ListingEditor: () => null }));

const data = { name: "Submitted Tower", rera: "RERA-123", address: "Main Road", locality: "Hebbal", units: [], amenities: [], banks: [] };
const review = { id: 7, listing_id: 1, name: data.name, builder: "Builder Company", status: "pending", data,
  documents: {}, submitted_at: "2026-12-06T06:00:00Z", reviewed_at: null, reviewed_by: null, note: "", approved_data: null, live: false };
let client: QueryClient;
beforeEach(() => {
  vi.clearAllMocks();
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(http.get).mockResolvedValue({ items: [review] });
  vi.mocked(http.post).mockResolvedValue({ ...review, status: "approved" });
});
afterEach(() => { cleanup(); client.clear(); });
function show(view: React.ReactNode) {
  render(<MemoryRouter><QueryClientProvider client={client}>{view}</QueryClientProvider></MemoryRouter>);
}

it("requires rejection comments and sends them with the decision", async () => {
  show(<ListingReviews />);
  const reject = await screen.findByRole("button", { name: "Reject with comments" });
  expect((reject as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(reject);
  expect(http.post).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText(/^Comments to the builder/), { target: { value: "Upload a legible RERA certificate." } });
  fireEvent.click(reject);
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/admin/listing-reviews/7/decision", {
    decision: "rejected", note: "Upload a legible RERA certificate.", rera_checked: false, documents_checked: false }));
});

it("renders structured project details as readable fields and lists in both versions", async () => {
  vi.mocked(http.get).mockResolvedValue({ items: [{ ...review,
    approved_data: { ...data, units: [{ Configuration: "1 BHK", "Units available": 0 }], amenities: ["Old garden"], banks: ["Old bank"], featured: false },
    data: { ...data, units: [{ Configuration: "3 BHK", "Carpet area (sq ft)": 1250, "Price from (₹ L)": 95, "Units available": 8 }],
      amenities: ["Swimming pool", "Gym"], banks: ["Example bank"], featured: true, extra_details: { parking: { covered: true } } },
  }] });
  show(<ListingReviews />);
  await screen.findByText("Changes from the last approved version");
  const unitRow = screen.getByRole("rowheader", { name: "Units and prices" }).closest("tr")!;
  expect(within(unitRow).getByText("1 BHK")).toBeTruthy();
  expect(within(unitRow).getByText("3 BHK")).toBeTruthy();
  expect(within(unitRow).getByText("Carpet area (sq ft)")).toBeTruthy();
  expect(within(unitRow).getByText("1,250")).toBeTruthy();
  expect(within(unitRow).getByText("0")).toBeTruthy();
  expect(screen.getByText("Swimming pool").closest("li")).toBeTruthy();
  expect(screen.getByText("Example bank").closest("li")).toBeTruthy();
  expect(screen.getByText("Old bank")).toBeTruthy();
  const featureRow = screen.getByRole("rowheader", { name: "Featured project" }).closest("tr")!;
  expect(within(featureRow).getByText("No")).toBeTruthy();
  expect(within(featureRow).getByText("Yes")).toBeTruthy();
  expect(screen.getByText("Covered")).toBeTruthy();
  expect(document.querySelector(".review-changes pre")).toBeNull();
  expect(document.querySelector(".review-changes")?.textContent).not.toContain('"Configuration"');
});

it("requires both document checks before approval and preserves admin comments", async () => {
  show(<ListingReviews />);
  const approve = await screen.findByRole("button", { name: "Approve and publish" });
  expect((approve as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("I checked the RERA number against the registration record"));
  expect((approve as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("I checked the supporting documents for this project"));
  fireEvent.change(screen.getByLabelText(/^Comments to the builder/), { target: { value: "Verified." } });
  fireEvent.click(approve);
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/admin/listing-reviews/7/decision", {
    decision: "approved", note: "Verified.", rera_checked: true, documents_checked: true }));
});

it("keeps unapproved and rejected projects outside the approved portfolio", async () => {
  const listing = (id: number, name: string, status: string, approved: boolean) => ({
    id, name, data, review: { status, has_approved_version: approved, live: approved, note: status === "rejected" ? "Correct the certificate." : "" },
    photo_count: 0, score: 0, missing: [], activity: {}, cover: null,
  });
  vi.mocked(http.get).mockImplementation(async (path: string) => path.includes("/listings") ? {
    items: [listing(1, "Published Tower", "approved", true), listing(2, "Pending Tower", "pending", false), listing(3, "Rejected Tower", "rejected", false)],
    blank: data, options: {}, stand_in_note: null,
  } : { builder: { name: "Builder Company" }, cities: [], city: "", projects: [], counts: { projects: 0 } });
  show(<Portfolio />);
  const heading = await screen.findByRole("heading", { name: "Approved portfolio" });
  const approved = within(heading.closest("section")!);
  expect(approved.getByText("Published Tower")).toBeTruthy();
  expect(approved.queryByText("Pending Tower")).toBeNull();
  expect(approved.queryByText("Rejected Tower")).toBeNull();
  const submissions = within(screen.getByRole("heading", { name: "Drafts and submissions" }).closest("section")!);
  expect(submissions.getByText("Pending Tower")).toBeTruthy();
  expect(submissions.getByText("Rejected Tower")).toBeTruthy();
  expect(submissions.getByText("Correct the certificate.")).toBeTruthy();
});

it("labels catalogue demo projects separately from projects awaiting admin approval", async () => {
  const listing = (id: number, name: string, legacy: boolean) => ({ id, name, data,
    review: { status: legacy ? "draft" : "pending", has_approved_version: false, legacy_catalogue: legacy, live: legacy, note: "" },
    photo_count: 0, score: 0, missing: [], activity: {}, cover: null });
  vi.mocked(http.get).mockImplementation(async (path: string) => path.includes("/listings") ? {
    items: [listing(1, "Catalogue example", true), listing(2, "My new project", false)],
    demo_mode: true, blank: data, options: {}, stand_in_note: "Sample catalogue projects",
  } : { builder: { name: "Evergreen Properties" }, cities: [], city: "", projects: [], counts: { projects: 0 } });
  show(<Portfolio />);
  const demo = within((await screen.findByRole("heading", { name: "Catalogue demo projects" })).closest("section")!);
  expect(demo.getByText("Catalogue example")).toBeTruthy();
  expect(demo.queryByText("My new project")).toBeNull();
  const submissions = within(screen.getByRole("heading", { name: "Drafts and submissions" }).closest("section")!);
  expect(submissions.getByText("My new project")).toBeTruthy();
  expect(submissions.queryByText("Catalogue example")).toBeNull();
});
