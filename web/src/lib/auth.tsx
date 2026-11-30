// Who is signed in, for every page. The session lives in an HttpOnly cookie, so the app asks
// /api/me rather than reading anything itself.
import { createContext, useContext, type ReactNode } from "react";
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
  const me = useQuery({ queryKey: ["me"], queryFn: () => http.get<{ user: Me | null }>("/api/me"), staleTime: 5 * 60_000 });
  const setUser = (user: Me | null) => {
    if (me.data?.user?.id !== user?.id) client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" && q.queryKey[0] !== "places" });
    client.setQueryData(["me"], { user });
  };
  const signOut = async () => {
    await http.post("/api/auth/signout");
    setUser(null);
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" && q.queryKey[0] !== "places" });
    // Leave nothing of this account on a shared device: answers, compare lists and saved views.
    try {
      for (const key of Object.keys(localStorage)) if (key.startsWith("pc.")) localStorage.removeItem(key);
    } catch { /* storage blocked: nothing was kept */ }
  };
  return (
    <Context.Provider value={{ user: me.data?.user ?? null, loading: me.isPending, setUser, signOut }}>
      {children}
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
