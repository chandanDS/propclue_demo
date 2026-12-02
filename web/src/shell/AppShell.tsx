// The frame around every page except the full-screen map: header, role navigation, account.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { homeFor, useAuth, type Role } from "../lib/auth";
import { http } from "../lib/http";
import { Button } from "../ui/kit";
import { BuyerAssistant } from "../ui/BuyerAssistant";

export const NAV: Record<Role | "visitor", [string, string][]> = {
  visitor: [["/map", "Map"], ["/search", "Search"], ["/compare", "Compare"]],
  buyer: [["/map", "Map"], ["/search", "Search"], ["/compare", "Compare"], ["/me", "Saved"]],
  builder: [["/builder", "Enquiries"], ["/builder/projects", "Your projects"], ["/builder/portfolio", "Portfolio"], ["/builder/campaigns", "Campaigns"],
    ["/builder/demand", "Buyer demand"], ["/builder/sites", "Site insights"], ["/builder/leads", "Leads"], ["/map", "Map"]],
  channel_partner: [["/partner", "Referrals"], ["/map", "Map"], ["/search", "Search"]],
  admin: [["/admin", "Platform"], ["/admin/accounts", "Account roles"], ["/admin/project-claims", "Project claims"], ["/admin/reviews", "Listing reviews"], ["/admin/data", "Data coverage"], ["/admin/markets", "Markets"], ["/map", "Map"],
    ["/search", "Search"]],
};

export function Brand() {
  return (
    <Link className="brand" to="/" aria-label="PropClue home">
      <span className="brand-mark" aria-hidden="true">P</span>
      <span className="brand-name">Prop<span>clue</span></span>
    </Link>
  );
}

interface Notice { id: number; title: string; body: string; page: string; read: boolean; created_at: string }

export function Bell() {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const box = useRef<HTMLDivElement>(null);
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => http.get<{ unread: number; items: Notice[] }>("/api/notifications"),
    enabled: !!user, refetchInterval: 60_000 });
  useClickAway(box, () => setOpen(false), open);
  if (!user) return null;
  const toggle = async () => {
    setOpen((o) => !o);
    if (!open && q.data?.unread) {
      await http.post("/api/notifications/read");
      client.invalidateQueries({ queryKey: ["notifications"] });
    }
  };
  return (
    <div className="account bell" ref={box}>
      <button type="button" className="float-button icon-only" onClick={toggle} aria-expanded={open}
        aria-label={`Notifications${q.data?.unread ? `, ${q.data.unread} new` : ""}`}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8" /><path d="M10 21a2 2 0 0 0 4 0" /></svg>
      </button>
      {!!q.data?.unread && <span className="bell-dot">{q.data.unread}</span>}
      {open && (
        <div className="menu notices">
          <div className="menu-head"><b>Notifications</b></div>
          {q.data?.items.length ? q.data.items.map((n) => (
            <div key={n.id} className={`notice-item ${n.read ? "" : "unread"}`}>
              <b>{n.title}</b>
              {n.body && <span>{n.body}</span>}
              <small>{new Date(n.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</small>
            </div>
          )) : <p className="menu-empty">Nothing new. Updates on your requests show here.</p>}
        </div>
      )}
    </div>
  );
}

function useClickAway(ref: React.RefObject<HTMLElement | null>, onAway: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const down = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) onAway(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onAway(); };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [ref, onAway, active]);
}

export function AccountMenu({ signInLabel = "Sign in" }: { signInLabel?: string } = {}) {
  const { user, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  useClickAway(box, () => setOpen(false), open);
  if (!user) {
    return (
      <div className="head-auth">
        <Button tone="ghost" onClick={() => navigate("/signin")}>{signInLabel}</Button>
        <Button tone="primary" className="head-signup" onClick={() => navigate("/signup")}>Create account</Button>
      </div>
    );
  }
  const initials = user.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <div className="account" ref={box}>
      <button type="button" className="avatar" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="Your account">{initials}</button>
      {open && (
        <div className="menu" role="menu">
          <div className="menu-head"><b>{user.name}</b><span>{user.email}</span></div>
          <Link to={homeFor(user.role)} onClick={() => setOpen(false)}>Home</Link>
          {user.role === "buyer" && <Link to="/me" onClick={() => setOpen(false)}>Saved and requests</Link>}
          {user.role === "buyer" && <Link to={`/start?edit=1&next=${encodeURIComponent(window.location.pathname + window.location.search)}`} onClick={() => setOpen(false)}>Your preferences</Link>}
          <Link to="/privacy" onClick={() => setOpen(false)}>Privacy and sign-in</Link>
          <button type="button" onClick={async () => { setOpen(false); await signOut(); window.location.replace("/"); }}>Sign out</button>
        </div>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const links = NAV[user?.role ?? "visitor"];
  return (
    <div className="page">
      <header className="page-head">
        <div className="page-head-inner">
          <Brand />
          <nav className="nav" aria-label="Main">
            {links.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/builder" || to === "/admin"}>{label}</NavLink>
            ))}
          </nav>
          <div className="head-actions">
            {(!user || user.role === "buyer") && <BuyerAssistant />}
            <Bell />
            <AccountMenu />
          </div>
        </div>
      </header>
      <main className="page-main">{children}</main>
    </div>
  );
}

export function PageTitle({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-title">
      <div>
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      {actions && <div className="head-actions">{actions}</div>}
    </div>
  );
}
