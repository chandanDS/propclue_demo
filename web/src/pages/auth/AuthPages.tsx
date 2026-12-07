// Sign in, create an account, forgotten password and reset. Same rules as the Streamlit app,
// because both call auth.py through the API.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { homeFor, useAuth, type Me } from "../../lib/auth";
import { http } from "../../lib/http";
import { Button, Checkbox, ErrorNote, Field, Input } from "../../ui/kit";
import { Brand } from "../../shell/AppShell";

function AccountTabs({ value, onChange }: { value: string; onChange: (role: string) => void }) {
  const roles = [["buyer", "Buyer"], ["builder", "Builder"], ["channel_partner", "Channel partner"], ["admin", "Admin"]];
  return <div className="segmented auth-account-tabs" role="radiogroup" aria-label="I am a">
    {roles.map(([role, label], index) => <button key={role} type="button" role="radio" aria-checked={value === role}
      tabIndex={value === role ? 0 : -1} onClick={() => onChange(role)}
      onKeyDown={(event) => {
        const step = ["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 0;
        if (!step && !["Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? 0 : event.key === "End" ? roles.length - 1 : (index + step + roles.length) % roles.length;
        onChange(roles[next][0]);
        (event.currentTarget.parentElement?.children[next] as HTMLButtonElement)?.focus();
      }}>{label}</button>)}
  </div>;
}

function AuthFrame({ title, lede, children, foot }: { title: string; lede: string; children: ReactNode; foot?: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-side" aria-hidden="true">
        <div className="auth-side-inner">
          <Brand />
          <h2>See what's around a home before you buy it.</h2>
          <p>Official ward boundaries, metro, schools and hospitals on one map, with every figure labelled by where it came from.</p>
        </div>
      </div>
      <div className="auth-main">
        <div className="auth-card">
          <div className="auth-brand"><Brand /></div>
          <h1>{title}</h1>
          <p className="auth-lede">{lede}</p>
          {children}
          {foot && <div className="auth-foot">{foot}</div>}
        </div>
      </div>
    </div>
  );
}

function useAfterSignIn() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  return (user: Me) => {
    setUser(user);
    const next = params.get("next");
    navigate(next && next.startsWith("/") && !next.startsWith("//") ? next : user.role === "admin" ? "/admin/reviews" : user.role === "buyer" && !user.profile ? "/start" : homeFor(user.role), { replace: true });
  };
}

export function SignIn() {
  const done = useAfterSignIn();
  const [params] = useSearchParams();
  const [role, setRole] = useState(() => params.get("role") ?? (params.get("next")?.startsWith("/admin") ? "admin" : "buyer"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [keep, setKeep] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { done((await http.post<{ user: Me }>("/api/auth/signin", { email, password, keep, ...(role === "admin" ? { role: "admin" } : {}) })).user); }
    catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthFrame title={role === "admin" ? "PropClue admin sign-in" : "Welcome back"} lede={role === "admin" ? "Sign in with your admin account to review builder projects and approve or reject them with comments." : "Sign in to see your saved homes, searches and requests."}
      foot={<>New to PropClue? <Link to={`/signup${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}>Create an account</Link></>}>
      {params.get("reset") === "complete" && <p role="status">Password changed. All previous sessions have ended. Sign in with your new password.</p>}
      <form className="form" onSubmit={submit}>
        {error ? <ErrorNote error={error} /> : null}
        <AccountTabs value={role} onChange={(value) => { setRole(value); setError(null); }} />
        <Field label="Email"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
        <Field label="Password"><Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        <div className="form-row">
          <Checkbox label="Keep me signed in on this private device (up to 14 days)" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
          <Link to="/forgot" className="link">Forgot password?</Link>
        </div>
        <Button tone="primary" size="lg" type="submit" busy={busy}>Sign in</Button>
      </form>
    </AuthFrame>
  );
}

export function SignUp() {
  const done = useAfterSignIn();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [form, setForm] = useState(() => ({ name: "", email: "", password: "",
    role: params.get("role") === "builder" ? "builder" : ["partner", "channel_partner"].includes(params.get("role") ?? "") ? "channel_partner" : "buyer",
    builder_company: "", partner_company: "" }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm(f => ({ ...f, [k]: e.target.value }));
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    const { builder_company, partner_company, ...account } = form;
    const body = { ...account, ...(form.role === "builder" ? { builder_company } : form.role === "channel_partner" ? { partner_company } : {}) };
    try { done((await http.post<{ user: Me }>("/api/auth/signup", body)).user); }
    catch (err) { setError(err); } finally { setBusy(false); }
  };
  return <AuthFrame title="Create your account" lede="Your favourites, searches and requests stay with your account."
    foot={<>Already have an account? <Link to="/signin">Sign in</Link></>}>
    <form className="form" onSubmit={submit}>
      {error ? <ErrorNote error={error} /> : null}
      <AccountTabs value={form.role} onChange={(role) => role === "admin" ? navigate("/signin?role=admin") : setForm(f => ({ ...f, role }))} />
      <Field label="Your name"><Input autoComplete="name" value={form.name} onChange={set("name")} required /></Field>
      <Field label="Email" hint="Use an inbox you can open. It's how you get back in."><Input type="email" autoComplete="email" value={form.email} onChange={set("email")} required /></Field>
      <Field label="Password" hint="At least 8 characters."><Input type="password" autoComplete="new-password" value={form.password} onChange={set("password")} required minLength={8} /></Field>
      {form.role === "builder" && <Field label="Builder company" hint="Your private workspace. Existing catalogue projects must be claimed and confirmed by an admin."><Input autoComplete="organization" value={form.builder_company} onChange={set("builder_company")} maxLength={100} required /></Field>}
      {form.role === "channel_partner" && <Field label="Your company (optional)"><Input autoComplete="organization" value={form.partner_company} onChange={set("partner_company")} maxLength={120} /></Field>}
      {form.role === "builder" && <p className="fine">New projects go to PropClue admin for approval before appearing in your approved portfolio or to buyers.</p>}
      {form.role === "channel_partner" && <p className="fine">Your partner account will wait for approval before you can send referrals.</p>}
      <Button tone="primary" size="lg" type="submit" busy={busy}>Create account</Button>
      <p className="fine">By creating an account you accept the <Link to="/legal/terms">terms of use</Link>, and PropClue stores your details to run your account as the <Link to="/legal/privacy">privacy policy</Link> explains. You choose about analytics on the next screen.</p>
    </form>
  </AuthFrame>;
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<{ message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { setSent(await http.post("/api/auth/forgot", { email })); } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthFrame title={sent ? "Check your inbox" : "Reset your password"}
      lede={sent ? sent.message : "Enter your email and we'll send you a link to set a new password."}
      foot={<Link to="/signin">Back to sign in</Link>}>
      {!sent ? (
        <form className="form" onSubmit={submit}>
          {error ? <ErrorNote error={error} /> : null}
          <Field label="Email"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Button tone="primary" size="lg" type="submit" busy={busy}>Send reset link</Button>
        </form>
      ) : null}
    </AuthFrame>
  );
}

export function Reset() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const navigate = useNavigate();
  const check = useQuery({ queryKey: ["reset", token], queryFn: () => http.get<{ valid: boolean }>(`/api/auth/reset/${encodeURIComponent(token)}`), enabled: !!token });
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await http.post("/api/auth/reset", { token, password }); window.dispatchEvent(new Event("propclue:session-ended")); navigate("/signin?reset=complete", { replace: true }); } catch (err) { setError(err); } finally { setBusy(false); }
  };
  const invalid = !token || check.data?.valid === false;
  return (
    <AuthFrame title={invalid ? "This link has expired" : "Choose a new password"}
      lede={invalid ? "Reset links work once, for 30 minutes. Ask for a new one." : "All sessions will end. Sign in with your new password afterwards."}
      foot={<Link to={invalid ? "/forgot" : "/signin"}>{invalid ? "Get a new link" : "Back to sign in"}</Link>}>
      {!invalid && (
        <form className="form" onSubmit={submit}>
          {error ? <ErrorNote error={error} /> : null}
          <Field label="New password" hint="At least 8 characters."><Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} /></Field>
          <Button tone="primary" size="lg" type="submit" busy={busy}>Save password</Button>
        </form>
      )}
    </AuthFrame>
  );
}

export function SignedInRedirect() {
  const { user, loading } = useAuth();
  const navigate = useNavigate();
  useEffect(() => { if (!loading && user) navigate(homeFor(user.role), { replace: true }); }, [user, loading, navigate]);
  return null;
}
