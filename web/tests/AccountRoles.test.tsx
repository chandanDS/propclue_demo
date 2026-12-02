import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import Accounts from "../src/pages/admin/Accounts";
import { SignUp } from "../src/pages/auth/AuthPages";
import { http } from "../src/lib/http";
const { setUser } = vi.hoisted(() => ({ setUser: vi.fn() }));
vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, qs: () => "" }));
vi.mock("../src/lib/auth", () => ({ useAuth: () => ({ user: null, setUser }), homeFor: () => "/start" }));
vi.mock("../src/shell/AppShell", () => ({ AppShell: ({ children }: any) => <main>{children}</main>,
  PageTitle: ({ title, children }: any) => <header>{title}{children}</header>, Brand: () => <span>PropClue</span> }));
const buyer = { id: 3, name: "Buyer One", email: "buyer@roles.test", role: "buyer", builder: null };
let client: QueryClient;
beforeEach(() => {
  vi.clearAllMocks();
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(http.get).mockImplementation(async (path: string) => path.includes("role-changes") ? { items: [] } :
    { items: [buyer], total: 1, page: 1, page_size: 25 });
  vi.mocked(http.put).mockResolvedValue({ reauthenticate: false });
  vi.mocked(http.post).mockResolvedValue({ user: { ...buyer, profile: null } });
});
afterEach(() => { cleanup(); client.clear(); });
function Location() { return <span data-testid="location">{useLocation().pathname}</span>; }
function show(view: "signup" | "accounts", path = "/admin/accounts") {
  render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={client}>
    {view === "signup" ? <SignUp /> : <Accounts />}<Location />
  </QueryClientProvider></MemoryRouter>);
}
it("signup never offers or submits a role even when a builder URL is supplied", async () => {
  show("signup", "/signup?role=builder&admin=true");
  expect(screen.queryByRole("radiogroup")).toBeNull();
  expect(screen.queryByLabelText("Builder company")).toBeNull();
  expect(screen.getByText(/New accounts start as buyers/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "New buyer" } });
  fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "new@roles.test" } });
  fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "Valid-password-2026" } });
  fireEvent.click(screen.getByRole("button", { name: "Create account", exact: true }));
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/auth/signup", {
    name: "New buyer", email: "new@roles.test", password: "Valid-password-2026" }));
  expect(setUser).toHaveBeenCalledWith(expect.objectContaining({ role: "buyer" }));
});
it("admin grants require an explicit role, company and reason", async () => {
  show("accounts");
  fireEvent.click(await screen.findByRole("button", { name: "Change role for Buyer One" }));
  const save = screen.getByRole("button", { name: "Save role change" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("New role"), { target: { value: "builder" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Confirmed builder identity" } });
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Builder company"), { target: { value: "Builder workspace" } });
  expect(save.disabled).toBe(false);
  fireEvent.click(save);
  await waitFor(() => expect(http.put).toHaveBeenCalledWith("/api/admin/accounts/3/role", {
    role: "builder", expected_role: "buyer", reason: "Confirmed builder identity", builder_company: "Builder workspace" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
it("displays who changed a role, the reason and time", async () => {
  vi.mocked(http.get).mockImplementation(async (path: string) => path.includes("role-changes") ? {
    items: [{ id: 1, actor_id: 2, actor_name: "Existing Admin", target_user_id: 3, target_name: "Buyer One",
      from_role: "buyer", to_role: "builder", reason: "Verified identity", at: "2026-11-30T10:00:00Z" }]
  } : { items: [buyer], total: 1, page: 1, page_size: 25 });
  show("accounts");
  expect(await screen.findByText("Existing Admin (#2)")).toBeTruthy();
  expect(screen.getByText("Buyer → Builder")).toBeTruthy();
  expect(screen.getByText("Verified identity")).toBeTruthy();
});
it("keeps a rejected role change visible and offers an account reload", async () => {
  vi.mocked(http.put).mockRejectedValue(new Error("This account's role changed. Reload the account before continuing."));
  show("accounts");
  fireEvent.click(await screen.findByRole("button", { name: "Change role for Buyer One" }));
  fireEvent.change(screen.getByLabelText("New role"), { target: { value: "admin" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Admin approval" } });
  fireEvent.click(screen.getByRole("button", { name: "Save role change" }));
  await screen.findByText(/This account's role changed/);
  expect(screen.getByRole("dialog")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Reload accounts" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
it("ends the current browser session after an admin changes their own role", async () => {
  vi.mocked(http.get).mockImplementation(async (path: string) => path.includes("role-changes") ? { items: [] } :
    { items: [{ ...buyer, id: 2, name: "Current Admin", role: "admin" }], total: 1, page: 1, page_size: 25 });
  vi.mocked(http.put).mockResolvedValue({ reauthenticate: true });
  const ended = vi.fn(); window.addEventListener("propclue:session-ended", ended);
  show("accounts");
  fireEvent.click(await screen.findByRole("button", { name: "Change role for Current Admin" }));
  fireEvent.change(screen.getByLabelText("New role"), { target: { value: "buyer" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Hand over admin responsibility" } });
  fireEvent.click(screen.getByRole("button", { name: "Save role change" }));
  await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/signin"));
  expect(ended).toHaveBeenCalledOnce(); window.removeEventListener("propclue:session-ended", ended);
});
