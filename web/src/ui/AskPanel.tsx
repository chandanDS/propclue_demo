// Ask PropClue, beside the map. Answers come from rules over the localities in view and say so.
// Areas an answer names are numbered on the map; tap one to open it.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { http } from "../lib/http";
import type { BuyerProfile } from "../lib/profile";

export interface Ranked { id: string; name: string; lat: number; lon: number }
interface Reply { text: string; focus: string | null; ranked: Ranked[]; note: string; areas_considered: number }
interface Turn { question: string; reply?: Reply; error?: string }

const TEMPLATES = [
  "Cheapest areas here",
  "Best connected areas",
  "Good areas for families",
  "Areas near my office",
  "Under ₹8,000 per sq ft",
];

interface Props {
  /** A question to ask as soon as the panel opens, for example from a landing page link. */
  initial?: string | null;
  /** Keep answers to this city (from a link), whatever the map shows. */
  city?: string | null;
  open: boolean;
  onClose: () => void;
  bbox: () => [number, number, number, number] | null;
  scope: string;
  profile: BuyerProfile | null;
  onAnswer: (ranked: Ranked[], focus: string | null) => void;
  onPick: (id: string) => void;
}

export function AskPanel({ initial, city, open, onClose, bbox, scope, profile, onAnswer, onPick }: Props) {
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const asked = useRef(false);
  useEffect(() => {
    if (!open || !initial || asked.current) return;
    // Give the map a moment to settle on the city, so the answer covers what's on screen.
    const t = window.setTimeout(() => { asked.current = true; void ask(initial); }, 1800);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initial]);
  if (!open) return null;

  const ask = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    setText("");
    setBusy(true);
    setTurns((t) => [...t, { question: q }]);
    try {
      const reply = await http.post<Reply>("/api/ask", { question: q, bbox: bbox(), scope: city ?? scope, city: city ?? "", workplace: profile?.workplace ?? null });
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, reply } : x)));
      onAnswer(reply.ranked, reply.focus);
    } catch (e) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: (e as Error).message } : x)));
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void ask(text); };

  return (
    <aside className="ask" aria-label="Ask PropClue">
      <header className="ask-head">
        <div>
          <b>Ask PropClue</b>
          <small>About the areas on your screen{scope ? `, in ${scope}` : ""}</small>
        </div>
        <button type="button" className="icon-button" onClick={() => { onAnswer([], null); onClose(); }} aria-label="Close Ask PropClue">×</button>
      </header>
      <div className="ask-body">
        {turns.length === 0 && (
          <div className="ask-start">
            <p className="fine">Try one of these, or ask your own. Zoom the map to the part of the city you mean first.</p>
            <div className="chips-row">
              {TEMPLATES.map((t) => <button key={t} type="button" className="chip" onClick={() => ask(t)}>{t}</button>)}
            </div>
          </div>
        )}
        {turns.map((turn, i) => (
          <div key={i} className="ask-turn">
            <p className="ask-q">{turn.question}</p>
            {turn.error ? <p className="error-note">{turn.error}</p> : !turn.reply ? <div className="skeleton small" /> : (
              <div className="ask-a">
                <p>{turn.reply.text}</p>
                {turn.reply.ranked.length > 0 && (
                  <ol className="ask-list">
                    {turn.reply.ranked.map((r, n) => (
                      <li key={r.id}><button type="button" onClick={() => onPick(r.id)}><span>{n + 1}</span>{r.name}</button></li>
                    ))}
                  </ol>
                )}
                <small>{turn.reply.note}</small>
              </div>
            )}
          </div>
        ))}
      </div>
      <form className="ask-form" onSubmit={submit}>
        <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about prices, metro, families, your office" aria-label="Your question" />
        <button type="submit" className="btn btn-primary btn-md" disabled={busy || !text.trim()}>Ask</button>
      </form>
    </aside>
  );
}
