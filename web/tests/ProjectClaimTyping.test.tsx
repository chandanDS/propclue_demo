import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import ProjectClaims from "../src/pages/builder/ProjectClaims";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { get: vi.fn(), post: vi.fn() }, qs: () => "" }));
vi.mock("../src/shell/AppShell", () => ({ AppShell: ({ children }: any) => <main>{children}</main>,
  PageTitle: ({ title }: any) => <header>{title}</header> }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("keeps claim comments focused through typing, editing and query refreshes", async () => {
  vi.mocked(http.get).mockImplementation(async path => String(path).includes("project-catalogue") ? {
    items: [{ id: 55, name: "Test project", builder: "Test builder", city: "Bengaluru", locality: "Hebbal", ownership: "unassigned", claim_status: null }], total: 1,
  } : { items: [], demo_mode: false });
  vi.mocked(http.post).mockResolvedValue({ id: 1 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ProjectClaims /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Claim this project" }));
  const input = screen.getByLabelText(/Your connection to this project/) as HTMLTextAreaElement;
  input.focus();
  const text = "We own this project.\nContact: QA builder";
  for (let i = 1; i <= text.length; i++) {
    fireEvent.change(input, { target: { value: text.slice(0, i) } });
    expect(document.activeElement).toBe(input);
  }
  input.setSelectionRange(3, 6);
  await client.refetchQueries({ queryKey: ["builder", "project-claims"] });
  expect(document.activeElement).toBe(input);
  expect(input.selectionStart).toBe(3);
  expect(input.selectionEnd).toBe(6);
  expect(input.value).toBe(text);
  fireEvent.click(screen.getByRole("button", { name: "Send claim for confirmation" }));
  await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/builder/project-claims", { catalogue_id: 55, evidence: text }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  client.clear();
});
