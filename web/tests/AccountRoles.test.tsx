import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SignIn, SignUp } from "../src/pages/auth/AuthPages";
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
function show(view: "signup" | "signin", path = "/signup") {
  render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={client}>
    {view === "signup" ? <SignUp /> : <SignIn />}<Location />
  </QueryClientProvider></MemoryRouter>);
}
it("signup offers account tabs and respects builder links", async () => {
  show("signup", "/signup?role=builder&admin=true");
  expect(screen.getByRole("radio", { name: "Builder" }).getAttribute("aria-checked")).toBe("true");
  expect(screen.getAllByRole("radio").map(o => o.textContent)).toEqual(["Buyer", "Builder", "Channel partner", "Admin"]);
  fireEvent.change(screen.getByLabelText(/^Builder company/), { target: { value: "My builder" } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "New buyer" } });
  fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "new@roles.test" } });
  fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "Valid-password-2026" } });
  fireEvent.click(screen.getByRole("button", { name: "Create account", exact: true }));
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/auth/signup", {
    name: "New buyer", email: "new@roles.test", password: "Valid-password-2026", role: "builder", builder_company: "My builder" }));
  expect(setUser).toHaveBeenCalledWith(expect.objectContaining({ role: "buyer" }));
});
it("partner links select a partner account and remove builder-only fields", async () => {
  show("signup", "/signup?role=partner");
  expect(screen.getByRole("radio", { name: "Channel partner" }).getAttribute("aria-checked")).toBe("true");
  expect(screen.queryByLabelText(/^Builder company/)).toBeNull();
  expect(screen.getByLabelText("Your company (optional)")).toBeTruthy();
  fireEvent.click(screen.getByRole("radio", { name: "Buyer" }));
  expect(screen.queryByLabelText("Your company (optional)")).toBeNull();
});
it("account tabs support arrow-key navigation without submitting the form", () => {
  show("signup", "/signup");
  fireEvent.keyDown(screen.getByRole("radio", { name: "Buyer" }), { key: "ArrowRight" });
  expect(screen.getByRole("radio", { name: "Builder" }).getAttribute("aria-checked")).toBe("true");
  expect(screen.getByLabelText(/^Builder company/)).toBeTruthy();
  expect(http.post).not.toHaveBeenCalled();
});
it("the Admin tab opens sign-in without registering an admin", () => {
  show("signup", "/signup");
  fireEvent.click(screen.getByRole("radio", { name: "Admin" }));
  expect(screen.getByTestId("location").textContent).toBe("/signin");
  expect(http.post).not.toHaveBeenCalled();
});
it("admin sign-in checks the account role and opens the review queue", async () => {
  vi.mocked(http.post).mockResolvedValue({ user: { ...buyer, role: "admin" } });
  show("signin", "/signin?role=admin");
  expect(screen.getByRole("heading", { name: "PropClue admin sign-in" })).toBeTruthy();
  expect(screen.getByRole("radio", { name: "Admin" }).getAttribute("aria-checked")).toBe("true");
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "staff@roles.test" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Valid-password-2026" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in", exact: true }));
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/auth/signin", {
    email: "staff@roles.test", password: "Valid-password-2026", keep: true, role: "admin" }));
  await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/admin/reviews"));
});
