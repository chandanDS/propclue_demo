# T96: transactional email

Implemented in the local React/Python app. No real emails have been sent and no provider or DNS settings have been changed. Live delivery requires a Resend account/key and access to the chosen PropFTX sending domain's DNS.

## Implemented behavior

- The React Forgot password page queues a password reset email. Registered and unregistered addresses receive the same API response. Repeated requests are limited to one per account per minute. Neither the reset bearer token nor its URL is returned by the API or written to application logs.
- A signed-in builder who owns the project receives a new-enquiry/site-visit email. A buyer receives an email on request status changes, including closure. Delivery goes to the account inbox, never the buyer-supplied contact address. The builder's current ownership is checked again before sending a queued new-request message.
- Each template has escaped HTML and plain text. Request mail links to the appropriate signed-in workspace; it does not include buyer phone/contact details or make files public. A builder note is included on status changes.
- Request emails are optional. Privacy and sign-in has an Email notifications switch. Messages include a no-login unsubscribe link and RFC 8058 one-click headers. GET only displays a confirmation page; POST opts out, so ordinary link previews cannot unsubscribe users. Invalid tokens cannot change preferences. Queued optional messages are checked again at delivery. Password resets are essential and have no unsubscribe footer.
- Notifications in the app continue independently of email preferences.

## Durable delivery

`transactional_email.py` registers `email_outbox` and `email_preferences` on the existing SQLAlchemy Base. Startup creates these additive tables. New-request and status emails enter the outbox in the same database transaction as the request/event, so rolled-back events do not send mail. Uvicorn never sends mail during a request.

Run `python -m api.email_worker` as a separate service. It polls every 30 seconds, leases rows with an atomic update, retries transient failures with backoff (maximum ten attempts), and uses a stable Resend idempotency key per job. Active leases prevent another worker from taking the same job; stale leases can be recovered. A provider-accepted email is marked `sent` (provider acceptance does not guarantee inbox delivery). Permanent provider errors become `failed`; an administrator can inspect `/api/admin/email-status` and service logs, which contain job IDs/error codes rather than message bodies or addresses.

Request mail expires after 23 hours, before the provider's 24-hour idempotency window. Reset jobs and their links expire 30 minutes after the request. Reset tokens are derived in worker memory from a separate secret and job ID; only a SHA-256 token hash enters the existing reset-token table. Retries reproduce the same message/token. Payloads are cleared after send, suppression or expiry. Keep database backups private. Monitor provider delivery/bounce events in the Resend dashboard; automatic bounce/webhook suppression is outside this implementation.

## Cloud administrator setup

1. Choose a PropFTX-owned sending subdomain, for example `mail.propftx.com` (confirm the actual domain with the team). Add it in Resend. Copy the exact SPF, DKIM and any supporting MX records shown by that account to the authoritative DNS. Do not invent a DKIM key or replace an existing SPF policy with a second SPF record at the same host. Keep tracking disabled for security emails. Wait for the provider's domain verification to complete. Consider a domain-aligned DMARC policy appropriate to the team's mail setup.

2. Verify with the provider dashboard, or use the read-only helper from an authenticated administrator shell:

   ```powershell
   $env:RESEND_ADMIN_API_KEY = "<domain-management key>"
   $env:RESEND_DOMAIN_ID = "<provider domain UUID>"
   $env:PROPCLUE_EMAIL_DOMAIN = "mail.propftx.com"
   .\.venv\Scripts\python.exe -m api.email_worker --check-domain
   ```

   The helper prints public DNS record requirements/status and exits unsuccessfully unless the configured domain and SPF/DKIM are verified. Use a separate sending-only API key for the application. The API/worker do not need a domain-management key.

3. Create `/etc/propclue-demo/email.env` from `deploy/gcp/email.env.example`. Set:

   ```dotenv
   PROPCLUE_EMAIL_ENABLED=1
   RESEND_API_KEY=<sending-only key>
   PROPCLUE_EMAIL_FROM="PropClue <notifications@mail.propftx.com>"
   PROPCLUE_EMAIL_DOMAIN=mail.propftx.com
   PROPCLUE_EMAIL_DOMAIN_VERIFIED=1
   PROPCLUE_EMAIL_APP_URL=https://demo.propclue.com
   PROPCLUE_EMAIL_TOKEN_SECRET=<separate random secret of at least 32 characters>
   ```

   Only set `DOMAIN_VERIFIED=1` after actual provider/DNS verification. Generate the separate token secret once with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and keep it stable; rotating it invalidates the derivation for pending reset jobs. Keep all secrets outside git and React/Vite variables. `APP_URL` is trusted deployment configuration; the request's Host/Origin headers never choose reset destinations. Sender address must match the configured domain.

4. Set owner `root:propclue-demo` and permissions `640` on the file. The updated installer loads it for the API and installs `propclue-demo-email.service`. The file survives redeploys. The service is skipped when the file does not exist; it leaves queued jobs untouched when delivery is disabled or configuration is incomplete. After deploying the code and setting credentials, the VM administrator runs:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl restart propclue-demo-api propclue-demo-email
   sudo systemctl status propclue-demo-email
   sudo journalctl -u propclue-demo-email --since '10 minutes ago'
   ```

5. With authorized test inboxes, request one reset, create one buyer request and change its status. Check actual inbox delivery, link destinations, expiry/single use and preference behavior. Inspect received headers to confirm SPF/DKIM pass and domain alignment. Check the provider dashboard for rejected/bounced mail. Do not consider the DNS or live-delivery part complete until these checks pass.

## Local verification without sending

The app queues jobs without provider access; it does not silently fall back to logging reset links. Configuration is read from server environment variables. For an authorized local delivery run, set those variables in the worker terminal, then use `python -m api.email_worker --once` to process one batch. No delivery runs automatically in the development API process.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_transactional_email tests.test_enquiries tests.test_auth
cd web
npm run build
```

Tests use an isolated database and mock the provider boundary; they do not send mail or change DNS. Provider references: [sending API](https://resend.com/docs/api-reference/emails/send-email), [verified sending domains](https://resend.com/docs/dashboard/domains/introduction), [domain verification status](https://resend.com/docs/api-reference/domains/get-domain).
