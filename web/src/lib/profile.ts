// The buyer's first-visit answers. Visitors keep them in this browser; once signed in they are
// saved to the account. The map, search and scores read them through useBuyerProfile().
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "./auth";
import { http } from "./http";

export type Amenity = "school" | "hospital" | "metro" | "office" | "mall" | "dining" | "park" | "major_road";

export interface BuyerProfile {
  purpose?: "live" | "invest" | "both" | "exploring";
  city?: string;
  budget?: { min?: number; max?: number };
  configuration?: string;
  timeline?: string;
  household?: string[];
  workplace?: { name: string; lat: number; lon: number } | null;
  commute_minutes?: number;
  priorities?: Amenity[];
  loan?: "yes" | "no" | "unsure";
  analytics?: boolean;
  completed_at?: string;
}

export const AMENITIES: { key: Amenity; label: string; hint: string }[] = [
  { key: "school", label: "Schools", hint: "For children's daily travel" },
  { key: "hospital", label: "Hospitals", hint: "Care close by" },
  { key: "metro", label: "Metro", hint: "Open stations only" },
  { key: "office", label: "Offices and tech parks", hint: "Shorter commutes" },
  { key: "mall", label: "Malls", hint: "Shopping and cinemas" },
  { key: "dining", label: "Places to eat", hint: "Restaurants and cafes" },
  { key: "park", label: "Parks", hint: "Green space for walks and play" },
  { key: "major_road", label: "Main roads", hint: "Quick access by car" },
];

const KEY = "pc.profile";
const SEEN = "pc.onboarding";  // "answered" or "skipped": the questions never come back by themselves

export function markOnboarding(state: "answered" | "skipped") {
  try { localStorage.setItem(SEEN, state); } catch { /* private mode: lasts this visit */ }
}

function seenOnboarding(): boolean {
  try { return Boolean(localStorage.getItem(SEEN)); } catch { return false; }
}

function readLocal(): BuyerProfile | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeLocal(profile: BuyerProfile | null) {
  try {
    if (profile) localStorage.setItem(KEY, JSON.stringify(profile));
    else localStorage.removeItem(KEY);
  } catch { /* private mode: the profile lasts this visit only */ }
}

export function useBuyerProfile() {
  const { user, setUser } = useAuth();
  const [local, setLocal] = useState<BuyerProfile | null>(() => readLocal());

  // A visitor who answered and then signed in: carry the answers over to the account once.
  useEffect(() => {
    if (user && !user.profile && local?.completed_at) {
      http.put<{ user: typeof user }>("/api/me/profile", { answers: local }).then((r) => setUser(r.user)).catch(() => {});
    }
  }, [user, local, setUser]);

  const profile = user?.profile ?? local;
  const { loading } = useAuth();
  const save = useCallback(async (next: BuyerProfile) => {
    writeLocal(next);
    if (next.completed_at) markOnboarding("answered");
    setLocal(next);
    if (user) {
      const r = await http.put<{ user: typeof user }>("/api/me/profile", { answers: next });
      setUser(r.user);
    }
  }, [user, setUser]);
  const answered = Boolean(profile?.completed_at);
  // Ask the questions only when we know this person has neither answered nor skipped them.
  const shouldAsk = !loading && !answered && !seenOnboarding() && (!user || user.role === "buyer");
  return { profile, save, answered, shouldAsk };
}
