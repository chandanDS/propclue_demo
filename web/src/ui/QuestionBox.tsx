import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { http } from "../lib/http";
import { useVoice } from "../lib/voice";

export interface Ranked { id: string; name: string; lat: number; lon: number }
export interface Reply {
  text: string; speech: string; status: "grounded" | "not_available";
  focus: string | null; ranked: Ranked[]; note: string;
  sources: { label: string; href: string; method: string }[];
}
export interface QuestionContext {
  city?: string; scope?: string; bbox?: [number, number, number, number] | null;
  workplace?: { lat: number; lon: number } | null; listing_id?: number | null;
}
interface Turn { question: string; reply?: Reply; error?: string }

export function QuestionBox({ getContext, map = false, initial, onAnswer, onPick }: {
  getContext: () => QuestionContext; map?: boolean; initial?: string | null;
  onAnswer?: (reply: Reply) => void; onPick?: (id: string) => void;
}) {
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true), inFlight = useRef(false), asked = useRef(false);
  const current = useRef({ getContext, onAnswer }); current.current = { getContext, onAnswer };
  const askRef = useRef<(q: string, read: boolean) => Promise<void>>(async () => {});
  const voice = useVoice(setText, (q) => { void askRef.current(q, true); });
  const ask = async (question: string, read = false) => {
    const q = question.trim();
    if (!q || inFlight.current) return;
    inFlight.current = true; voice.stopSpeech(); setBusy(true); setText("");
    setTurns((old) => [...old.slice(-9), { question: q }]);
    try {
      const reply = await http.post<Reply>(map ? "/api/ask" : "/api/assistant/ask", { question: q, ...current.current.getContext() });
      if (!alive.current) return;
      setTurns((old) => old.map((turn, i) => i === old.length - 1 ? { ...turn, reply } : turn));
      current.current.onAnswer?.(reply);
      if (read) voice.speak(reply.speech);
    } catch (error) {
      if (alive.current) setTurns((old) => old.map((turn, i) => i === old.length - 1 ? { ...turn, error: (error as Error).message } : turn));
    } finally {
      inFlight.current = false;
      if (alive.current) setBusy(false);
    }
  };
  askRef.current = ask;
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    if (!initial || asked.current) return;
    const timer = window.setTimeout(() => { asked.current = true; void askRef.current(initial, false); }, 1800);
    return () => window.clearTimeout(timer);
  }, [initial]);
  const submit = (event: FormEvent) => { event.preventDefault(); void ask(text); };
  return <div className="qa-box">
    <div className="ask-body qa-body" aria-live="polite">
      {!turns.length && <div className="ask-start">
        <p>Ask in your own words. Answers cite PropClue data and say “Not available” when a detail is missing.</p>
        <div className="chips-row">{(map
          ? ["Where are homes less expensive around here?", "Which areas have better connectivity?"]
          : ["Which banks are listed for this project?", "What amenities and unit types are available?"]).map((q) =>
          <button key={q} type="button" className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
      </div>}
      {turns.map((turn, i) => <div className="ask-turn" key={i}>
        <p className="ask-q">{turn.question}</p>
        {turn.error ? <p className="error-note" role="alert">{turn.error}</p> : !turn.reply
          ? <p role="status">Checking PropClue data…</p> : <div className="ask-a">
            <p style={{ whiteSpace: "pre-line" }}>{turn.reply.text}</p>
            {!!turn.reply.sources.length && <div className="stack tight"><b>Sources</b>
              {turn.reply.sources.map((source, n) => <Link key={n} to={source.href}>{source.label}</Link>)}
            </div>}
            {!!turn.reply.ranked.length && onPick && <ol className="ask-list">{turn.reply.ranked.map((r, n) =>
              <li key={r.id}><button type="button" onClick={() => onPick(r.id)}><span>{n + 1}</span>{r.name}</button></li>)}</ol>}
            <small>{turn.reply.note}</small>
            {voice.canSpeak && <button className="btn btn-ghost btn-sm" type="button" onClick={() =>
              voice.speaking ? voice.stopSpeech() : voice.speak(turn.reply!.speech)}>{voice.speaking ? "Stop reading" : "Listen to answer"}</button>}
          </div>}
      </div>)}
    </div>
    <div className="qa-voice">
      <button className="btn btn-secondary btn-sm" type="button" aria-pressed={voice.listening}
        disabled={busy || !voice.canListen} onClick={voice.toggle}>{voice.listening ? "Stop microphone" : "Ask by voice"}</button>
      {voice.listening && <span role="status">Listening…</span>}
      {!voice.canListen && <small>Voice input is unavailable in this browser; please type.</small>}
      {!voice.canSpeak && <small>Audio playback is unavailable in this browser.</small>}
      {voice.error && <small role="alert">{voice.error}</small>}
    </div>
    <form className="ask-form" onSubmit={submit}>
      <input className="input" maxLength={1200} value={text} onChange={(e) => setText(e.target.value)} aria-label="Your question"
        placeholder="Ask about a project or area" disabled={busy} />
      <button type="submit" className="btn btn-primary btn-md" disabled={busy || voice.listening || !text.trim()}>Ask</button>
    </form>
    <p className="fine qa-disclosure">Questions and the relevant public PropClue records are sent to Groq. Your browser handles voice.</p>
  </div>;
}
