// Sign in, create an account, forgotten password and reset. Same rules as the Streamlit app,
// because both call auth.py through the API.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { homeFor, useAuth, type Me } from "../../lib/auth";
import { http } from "../../lib/http";
import { Button, Checkbox, ErrorNote, Field, Input, Select } from "../../ui/kit";
import { Brand } from "../../shell/AppShell";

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
    navigate(next && next.startsWith("/") && !next.startsWith("//") ? next : user.role === "buyer" && !user.profile ? "/start" : homeFor(user.role), { replace: true });
  };
}

export function SignIn() {
  const done = useAfterSignIn();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [keep, setKeep] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [params] = useSearchParams();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { done((await http.post<{ user: Me }>("/api/auth/signin", { email, password, keep })).user); }
    catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthFrame title="Welcome back" lede="Sign in to see your saved homes, searches and requests."
      foot={<>New to PropClue? <Link to={`/signup${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}>Create an account</Link></>}>
      <form className="form" onSubmit={submit}>
        {error ? <ErrorNote error={error} /> : null}
        <Field label="Email"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
        <Field label="Password"><Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        <div className="form-row">
          <Checkbox label="Keep me signed in" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
          <Link to="/forgot" className="link">Forgot password?</Link>
        </div>
        <Button tone="primary" size="lg" type="submit" busy={busy}>Sign in</Button>
      </form>
    </AuthFrame>
  );
}

const ROLES = ["Buyer", "Builder", "Channel partner"] as const;

export function SignUp() {
  const done = useAfterSignIn();
  const [params] = useSearchParams();
  // /signup?role=builder or ?role=partner comes from the builders' page.
  const [role, setRole] = useState<(typeof ROLES)[number]>(() =>
    params.get("role") === "builder" ? "Builder" : params.get("role") === "partner" ? "Channel partner" : "Buyer");
  const [form, setForm] = useState({ name: "", email: "", password: "", builder_id: "", partner_company: "", builder_company: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const options = useQuery({ queryKey: ["account-options"], queryFn: () => http.get<{ demo_mode: boolean }>("/api/auth/options") });
  const demo = options.data?.demo_mode ?? false;
  const builders = useQuery({ queryKey: ["builder-directory"], queryFn: () => http.get<{ id: number; name: string; city: string }[]>("/api/builders/directory"),
    enabled: role === "Channel partner" || (role === "Builder" && demo) });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const body = { ...form, role, builder_id: role === "Builder" && !demo ? null : form.builder_id ? Number(form.builder_id) : null };
      done((await http.post<{ user: Me }>("/api/auth/signup", body)).user);
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthFrame title="Create your account" lede="Your favourites, searches and requests stay with your account."
      foot={<>Already have an account? <Link to="/signin">Sign in</Link></>}>
      <form className="form" onSubmit={submit}>
        {error ? <ErrorNote error={error} /> : null}
        <div className="segmented wide" role="radiogroup" aria-label="I am a">
          {ROLES.map((r) => <button key={r} type="button" role="radio" aria-checked={role === r} onClick={() => setRole(r)}>{r}</button>)}
        </div>
        <Field label="Your name"><Input autoComplete="name" value={form.name} onChange={set("name")} required /></Field>
        <Field label="Email" hint="Use an inbox you can open. It's how you get back in."><Input type="email" autoComplete="email" value={form.email} onChange={set("email")} required /></Field>
        <Field label="Password" hint="At least 8 characters."><Input type="password" autoComplete="new-password" value={form.password} onChange={set("password")} required minLength={8} /></Field>
        {(role === "Channel partner" || (role === "Builder" && demo)) && (
          <Field label="Builder company" hint={role === "Builder" ? "The company you work for." : "The builder you sell for."}>
            <Select value={form.builder_id} onChange={set("builder_id")} required
              options={[["", builders.isPending ? "Loading companies" : "Choose a company"], ...(builders.data ?? []).map((b) => [String(b.id), `${b.name}, ${b.city}`] as [string, string])]} />
          </Field>
        )}
        {role === "Builder" && !demo && <Field label="Builder company" hint="Creates a private workspace. Claim your projects after sign-up; staff confirm access before you see their enquiries.">
          <Input value={form.builder_company} maxLength={100} onChange={set("builder_company")} required />
        </Field>}
        {role === "Channel partner" && <Field label="Your company (optional)"><Input value={form.partner_company} onChange={set("partner_company")} /></Field>}
        <Button tone="primary" size="lg" type="submit" busy={busy}>Create account</Button>
        <p className="fine">By creating an account you accept the <Link to="/legal/terms">terms of use</Link>, and PropClue stores your details to run your account as the <Link to="/legal/privacy">privacy policy</Link> explains. You choose about analytics on the next screen.</p>
      </form>
    </AuthFrame>
  );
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
  const done = useAfterSignIn();
  const check = useQuery({ queryKey: ["reset", token], queryFn: () => http.get<{ valid: boolean }>(`/api/auth/reset/${encodeURIComponent(token)}`), enabled: !!token });
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { done((await http.post<{ user: Me }>("/api/auth/reset", { token, password })).user); } catch (err) { setError(err); } finally { setBusy(false); }
  };
  const invalid = !token || check.data?.valid === false;
  return (
    <AuthFrame title={invalid ? "This link has expired" : "Choose a new password"}
      lede={invalid ? "Reset links work once, for 30 minutes. Ask for a new one." : "You'll be signed in after this, and signed out everywhere else."}
      foot={<Link to={invalid ? "/forgot" : "/signin"}>{invalid ? "Get a new link" : "Back to sign in"}</Link>}>
      {!invalid && (
        <form className="form" onSubmit={submit}>
          {error ? <ErrorNote error={error} /> : null}
          <Field label="New password" hint="At least 8 characters."><Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} /></Field>
          <Button tone="primary" size="lg" type="submit" busy={busy}>Save and sign in</Button>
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
