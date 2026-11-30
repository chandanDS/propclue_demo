import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CarePreferences } from "../src/pages/buyer/components/CarePreferences";
import { CareHistory } from "../src/ui/CareHistory";
import type { CareSummary } from "../src/lib/care";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), put: vi.fn(), post: vi.fn() } }));
const base: CareSummary = {
  consent: { email: false, whatsapp: false, cab: false, loan: false, reminders: false, reminder_channel: "email",
    cab_partner: "cab-key", loan_partner: "loan-key", pickup: "", contact_allowed: true, email_updates_enabled: true, version: 0 },
  options: { email_ready: true, whatsapp_ready: true, timezone: "Asia/Kolkata", reminder_hours: [24, 2],
    cab_partner: { name: "Configured cab partner", key: "cab-key", ready: true },
    loan_partner: { name: "Configured loan partner", key: "loan-key", ready: true } }, jobs: [],
};
beforeEach(() => { vi.mocked(http.get).mockResolvedValue(structuredClone(base)); });
afterEach(() => cleanup());
function show(data = base) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter><QueryClientProvider client={client}><CarePreferences requestId={42} initial={data} /></QueryClientProvider></MemoryRouter>);
  const details = screen.getByText("Visit help, permissions and delivery status").closest("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
}

it("requires explicit permissions and sends the current consent version", async () => {
  show();
  await waitFor(() => expect(http.get).toHaveBeenCalled());
  const email = screen.getByLabelText("Email my docket, location and visit updates to my account inbox") as HTMLInputElement;
  expect(email.checked).toBe(false);
  fireEvent.click(email);
  vi.mocked(http.put).mockResolvedValue({ ...base, consent: { ...base.consent, email: true, version: 1 } });
  fireEvent.click(screen.getByRole("button", { name: "Save permissions" }));
  await screen.findByText("Your permissions are saved.");
  expect(http.put).toHaveBeenCalledWith("/api/me/requests/42/care-consent", expect.objectContaining({ email: true, expected_version: 0, cab: false, loan: false }));
  expect(http.post).not.toHaveBeenCalled();
});

it("lets the buyer withdraw all permissions without triggering partner bookings", async () => {
  const data = { ...base, consent: { ...base.consent, email: true, cab: true, loan: true, version: 2, pickup: "My address" } };
  vi.mocked(http.get).mockResolvedValue(data);
  vi.mocked(http.put).mockResolvedValue({ ...base, consent: { ...base.consent, version: 3 } });
  show(data);
  await waitFor(() => expect(http.get).toHaveBeenCalled());
  fireEvent.click(screen.getByRole("button", { name: "Withdraw all visit-help permissions" }));
  await screen.findByText("Your permissions are saved.");
  expect(http.put).toHaveBeenCalledWith("/api/me/requests/42/care-consent", {
    expected_version: 2, email: false, whatsapp: false, cab: false, loan: false, reminders: false });
  expect(http.post).not.toHaveBeenCalled();
});

it("does not describe an accepted partner request as a confirmed booking", () => {
  render(<CareHistory jobs={[{ id: "job-1", action: "cab", channel: "partner", state: "accepted", provider_id: "partner-reference",
    due_at: "2030-01-01T00:00:00Z", updated_at: "2030-01-01T00:00:00Z", scheduled_at: null, last_error: "", result: {}, materials: {} }]} />);
  expect(screen.getByText(/Accepted by provider; awaiting final outcome/)).toBeTruthy();
  expect(screen.queryByText(/Booking confirmed by partner/)).toBeNull();
  expect(screen.queryByText(/Driver:/)).toBeNull();
});
