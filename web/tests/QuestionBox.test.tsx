import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { QuestionBox, type Reply } from "../src/ui/QuestionBox";
import { http } from "../src/lib/http";

vi.mock("../src/lib/http", () => ({ http: { post: vi.fn() } }));
const reply: Reply = { text: "Test Area: 6200. Source: PropClue (generated).", speech: "Test Area: 6200 Indian rupees.",
  status: "grounded", note: "Generated figures are labelled.", focus: "area", ranked: [{ id: "area", name: "Test Area", lat: 12, lon: 77 }],
  sources: [{ label: "PropClue locality pipeline", href: "/map?at=locality%3Aarea", method: "generated" }] };

class Recognition {
  static current: Recognition;
  lang = ""; interimResults = false; continuous = false;
  onresult: ((event: unknown) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn(); stop = vi.fn(); abort = vi.fn();
  constructor() { Recognition.current = this; }
}
class Utterance {
  lang = ""; onend: (() => void) | null = null; onerror: (() => void) | null = null;
  constructor(public text: string) {}
}
const speak = vi.fn(), cancel = vi.fn();
beforeEach(() => {
  vi.mocked(http.post).mockResolvedValue(reply);
  vi.stubGlobal("SpeechRecognition", Recognition);
  vi.stubGlobal("SpeechSynthesisUtterance", Utterance);
  vi.stubGlobal("speechSynthesis", { speak, cancel });
  speak.mockClear(); cancel.mockClear();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("grounded question boxes and browser voice", () => {
  it("sends natural questions and displays source links", async () => {
    render(<MemoryRouter><QuestionBox getContext={() => ({ listing_id: -1 })} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Which lenders are listed for this home?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await screen.findByText(reply.text);
    expect(http.post).toHaveBeenCalledWith("/api/assistant/ask", { question: "Which lenders are listed for this home?", listing_id: -1 });
    expect(screen.getByRole("link", { name: "PropClue locality pipeline" }).getAttribute("href")).toBe(reply.sources[0].href);
    fireEvent.click(screen.getByRole("button", { name: "Listen to answer" }));
    expect(speak).toHaveBeenCalled();
  });

  it("preserves map focus and highlighted areas", async () => {
    const onAnswer = vi.fn(), onPick = vi.fn();
    render(<MemoryRouter><QuestionBox map onAnswer={onAnswer} onPick={onPick} getContext={() => ({ bbox: [77, 12, 78, 13] })} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Show me better connected areas" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await screen.findByText(reply.text);
    expect(vi.mocked(http.post).mock.calls.at(-1)?.[0]).toBe("/api/ask");
    expect(onAnswer).toHaveBeenCalledWith(reply);
    fireEvent.click(screen.getByRole("button", { name: /Test Area/ }));
    expect(onPick).toHaveBeenCalledWith("area");
  });

  it("asks a spoken question, reads the response and stops on close", async () => {
    const view = render(<MemoryRouter><QuestionBox getContext={() => ({})} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    expect(Recognition.current.start).toHaveBeenCalled();
    act(() => Recognition.current.onresult?.({ results: [{ isFinal: true, 0: { transcript: "What is available here?" } }] }));
    await screen.findByText(reply.text);
    await waitFor(() => expect(speak).toHaveBeenCalled());
    expect(speak.mock.calls.at(-1)?.[0].text).toBe(reply.speech);
    expect(Recognition.current.stop).toHaveBeenCalled();
    view.unmount();
    expect(Recognition.current.abort).toHaveBeenCalled();
    expect(cancel).toHaveBeenCalled();
  });

  it("handles microphone denial and keeps typed input usable", async () => {
    render(<MemoryRouter><QuestionBox getContext={() => ({})} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    act(() => { Recognition.current.onerror?.({ error: "not-allowed" }); Recognition.current.onend?.(); });
    expect(screen.getByText(/Microphone permission was denied/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Tell me about this project" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await screen.findByText(reply.text);
  });

  it("offers a typed fallback without a speech-recognition implementation", async () => {
    vi.stubGlobal("SpeechRecognition", undefined);
    vi.stubGlobal("webkitSpeechRecognition", undefined);
    render(<MemoryRouter><QuestionBox getContext={() => ({})} /></MemoryRouter>);
    expect((screen.getByRole("button", { name: "Ask by voice" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Voice input is unavailable/)).toBeTruthy();
  });
});
