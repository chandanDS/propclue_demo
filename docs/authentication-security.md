# T14 account and session security

## Temporary local deferral

T14 is deferred for local Phase J validation when the API process is launched with
`PROPCLUE_LOCAL_DEFER_T14=1`. The implementation remains available for later activation.
This restores 14-day opaque access sessions, ordinary sign-out on the current device,
no rotating refresh token, no T14 attempt limiter, and no startup sign-in secret requirement.
Existing password verification, account separation, role checks, generic reset replies,
and password-reset revocation remain in place. Switching modes requires signing in again.

The launcher sets this override for its API process; it has not been added to `.env.local`.
While set, the API accepts only loopback clients using a localhost host. Bind both local
servers to loopback. Remove the override and restart to restore T14; production defaults
remain enabled. The local launcher is `deploy/local/start-phase-j.ps1`.

## Method and audit

This build secures the existing PropClue email/password account system. It already stores
bcrypt hashes and checks passwords; sign-in never creates a new account. Provider selection
with Amar remains a product decision. No OIDC provider or Amar approval has been assumed.

Before this change, access cookies lasted 14 days, ordinary logout revoked only one device,
and the API had no startup-secret validation or authentication attempt limiter. Forgot-password
already used a generic response, and password reset already attempted global session revocation.
The latter now happens atomically with the password change and reset-token consumption.

## Startup secret (P49)

Configure `PROPCLUE_AUTH_SECRET` with at least 32 random bytes using a secret manager or a
restricted environment file. The API fails startup before database initialization when it is
missing or too short. There is no built-in or demo secret. For local development only, the
root ignored `.env.local` can supply this value. A random local secret was provisioned during
this implementation; its value was not printed. Unit tests use an explicit test-only secret.

The GCP installer loads `/etc/propclue-demo/auth.env` if provided, alongside `app.env`.
Start from `deploy/gcp/auth.env.example`, protect the real file with root ownership and mode
600, and configure the secret before deployment. The legacy service also validates before
launch. Never commit real environment files. Rotating this secret invalidates existing tokens.
Existing 14-day SHA-256 session cookies are intentionally invalidated by the move to keyed hashes.

## Access and refresh (P50)

An access session expires no later than one hour after issuance. Activity does not extend it,
and previously stored long-lived rows are capped by their creation time. Access tokens are
opaque, unpredictable values; the database stores only HMAC hashes keyed by the configured secret.

Remembered sign-in issues a separate opaque refresh token in an HttpOnly, Secure-on-HTTPS,
SameSite=Lax cookie scoped to `/api`. Unchecked remembered sign-in issues no refresh token.
The POST refresh endpoint requires the CSRF header, atomically consumes and rotates the token,
revokes the prior access session and issues a new one-hour access session. A family has a fixed
14-day maximum lifetime; rotation never extends it. Reuse or expiry revokes the token family.
The browser shares one refresh attempt per tab and uses Web Locks to coordinate other tabs
when available. Browsers without Web Locks fail closed on a competing-token replay. Read
requests may retry once after renewal; writes require review and resubmission, so a delayed
action cannot silently execute under a different account.

## Revocation and saved work (P51)

Ordinary logout and logout-everywhere revoke all access and refresh sessions for the account.
Logout can use a refresh cookie when the access cookie has already expired. Password reset
atomically consumes all outstanding reset links, changes the password and revokes all sessions;
it does not automatically sign the user in again. The user must use the new password.

The React app clears private query caches and `pc.*` local storage at sign-out, identity change
and access expiry. Late in-flight identity responses are cancelled. BroadcastChannel clears
other tabs; other devices revalidate every 30 seconds and on focus. Server-side authorization
rejects revoked tokens immediately. Cached private pages are hidden while expiry renewal is
pending. Private API responses have `Cache-Control: no-store`.

Legacy Streamlit password forms are available only in explicit demo mode. In production,
visitors use the protected React sign-in page. Set `PROPCLUE_REACT_APP_URL` for a separate legacy origin. A valid API-issued
HttpOnly access cookie can still resume that account in Streamlit. Legacy sessions validate
on every rerun and every 30 seconds; JavaScript no longer writes authentication cookies.

## Attempt limits and reset responses (P53/P54)

The API allows 10 attempts in any rolling 60 seconds for sign-in and password-reset paths.
Each group has a client-address bucket; sign-in and reset requests also have separate account
buckets, keyed by the normalized identity whether or not an account exists. Reset-link checks,
forgot-password requests and reset submissions share the reset client bucket. Limits are
serialized by database upserts and shared by workers and restarts; there is no in-memory bypass.
The database stores keyed digests of identities and client addresses, not their raw values.

Responses use HTTP 429 and Retry-After on limit exhaustion. Raw X-Forwarded-For is not trusted
by the application: use uvicorn's trusted proxy configuration (the installer trusts loopback nginx).
Forgot-password returns the same status and message for a registered or unknown email. Password
hash verification also performs bcrypt work for unknown accounts. No reset links are logged.
Actual reset-mail delivery still requires the transactional email provider and worker configuration.

## Verification and references

Run `python -m unittest tests.test_auth_security tests.test_auth` and the existing isolated Python
regression suite, `cd web; npm test`, and `npm run build`. The security tests cover expiry,
refresh replay, concurrent refresh and throttling, global revocation, startup refusal, generic
reset responses, data isolation and the production legacy sign-in gate. Frontend tests cover
refresh coordination, cached-work removal, expiry and late-response races.

Design references: [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
and [OWASP forgot password](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).
