// The map-specific frame uses the same grounded service and voice controls as buyer QA.
import { QuestionBox } from "./QuestionBox";
import type { BuyerProfile } from "../lib/profile";
import type { Ranked } from "./QuestionBox";
export type { Ranked } from "./QuestionBox";

interface Props {
  initial?: string | null; city?: string | null; open: boolean; onClose: () => void;
  bbox: () => [number, number, number, number] | null; scope: string; profile: BuyerProfile | null;
  onAnswer: (ranked: Ranked[], focus: string | null) => void; onPick: (id: string) => void;
}
export function AskPanel({ initial, city, open, onClose, bbox, scope, profile, onAnswer, onPick }: Props) {
  if (!open) return null;
  return <aside className="ask" aria-label="Ask PropClue">
    <header className="ask-head"><div><b>Ask PropClue</b><small>About the visible map{scope ? `, in ${scope}` : ""}</small></div>
      <button type="button" className="icon-button" onClick={() => { onAnswer([], null); onClose(); }} aria-label="Close Ask PropClue">&#215;</button>
    </header>
    <QuestionBox map initial={initial} getContext={() => ({ bbox: bbox(), city: city ?? "", scope,
      workplace: profile?.workplace ? { lat: profile.workplace.lat, lon: profile.workplace.lon } : null })}
      onAnswer={(reply) => onAnswer(reply.ranked, reply.focus)} onPick={onPick} />
  </aside>;
}
