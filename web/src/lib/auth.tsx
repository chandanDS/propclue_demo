// Who is signed in, for every page. The session lives in an HttpOnly cookie, so the app asks
// /api/me rather than reading anything itself.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, useLocation } from "react-router";
import { http } from "./http";
import type { BuyerProfile } from "./profile";

export type Role = "buyer" | "builder" | "channel_partner" | "admin";

export interface Me {
  id: number;
  name: string;
  email: string;
  role: Role;
  city: string;
  builder: { id: number; name: string } | null;
  profile: BuyerProfile | null;
  session_expires_at?: string | null;
}

interface AuthState {
  user: Me | null;
  loading: boolean;
  setUser: (user: Me | null) => void;
  signOut: () => Promise<void>;
}

const Context = createContext<AuthState>({ user: null, loading: true, setUser: () => {}, signOut: async () => {} });

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [renewing, setRenewing] = useState(false);
  const me = useQuery({ queryKey: ["me"], queryFn: () => http.get<{ user: Me | null }>("/api/me"), staleTime: 0,
    refetchOnWindowFocus: "always", refetchInterval: q => q.state.data?.user ? 30_000 : false });
  const clearPrivate = useCallback(() => {
    const predicate = (q: { queryKey: readonly unknown[] }) => q.queryKey[0] !== "me" && q.queryKey[0] !== "places";
    void client.cancelQueries({ predicate });
    client.removeQueries({ predicate });
    try {
      for (const key of Object.keys(localStorage)) if (key.startsWith("pc.")) localStorage.removeItem(key);
    } catch { /* storage unavailable */ }
  }, [client]);
  const setUser = useCallback((user: Me | null) => {
    if (client.getQueryData<{ user: Me | null }>(["me"])?.user?.id !== user?.id) clearPrivate();
    client.setQueryData(["me"], { user });
  }, [client, clearPrivate]);
  const previous = useRef<number | null>(null);
  useEffect(() => {
    if (me.isPending) return;
    const id = me.data?.user?.id ?? null;
    if (id !== previous.current || !id) clearPrivate();
    previous.current = id;
  }, [me.data?.user?.id, me.isPending, clearPrivate]);
  useEffect(() => {
    const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("propclue-auth");
    const clear = () => { void client.cancelQueries({ queryKey: ["me"], exact: true }); clearPrivate(); client.setQueryData(["me"], { user: null }); };
    const onEnd = () => { clear(); channel?.postMessage("signed-out"); };
    if (channel) channel.onmessage = event => { if (event.data === "signed-out") clear(); };
    window.addEventListener("propclue:session-ended", onEnd);
    return () => { window.removeEventListener("propclue:session-ended", onEnd); channel?.close(); };
  }, [client, clearPrivate]);
  useEffect(() => {
    const deadline = me.data?.user?.session_expires_at;
    if (!deadline) return;
    const timer = window.setTimeout(() => {
      clearPrivate();
      void client.cancelQueries({ queryKey: ["me"], exact: true });
      setRenewing(true);
      void client.fetchQuery({ queryKey: ["me"], queryFn: () => http.get<{ user: Me | null }>("/api/me"), staleTime: 0 })
        .catch(() => { client.setQueryData(["me"], { user: null }); })
        .finally(() => setRenewing(false));
    }, Math.max(0, Date.parse(deadline) - Date.now()));
    return () => window.clearTimeout(timer);
  }, [me.data?.user?.session_expires_at, client, clearPrivate]);
  const signOut = async () => {
    await http.post("/api/auth/signout");
    window.dispatchEvent(new Event("propclue:session-ended"));
  };
  return (
    <Context.Provider value={{ user: me.data?.user ?? null, loading: me.isPending || renewing, setUser, signOut }}>
      {renewing ? <div className="page-loading" role="status">Checking your session…</div> : children}
    </Context.Provider>
  );
}

export function useAuth() {
  return useContext(Context);
}

/** Home page for each role after sign-in. */
export function homeFor(role: Role | undefined): string {
  if (role === "builder") return "/builder";
  if (role === "channel_partner") return "/partner";
  if (role === "admin") return "/admin";
  return "/map";
}

/** Wrap a page that needs an account, optionally of certain roles. */
export function RequireAuth({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="page-loading" aria-label="Loading" />;
  if (!user) return <Navigate to={`/signin?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  if (roles && !roles.includes(user.role) && user.role !== "admin") return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}
