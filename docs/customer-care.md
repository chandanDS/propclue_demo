# Consented customer care: docket, location, cab, loan and reminders

Implemented in React and Python. The former React simulation path has been replaced with a consent ledger, durable jobs, real email/WhatsApp transports and partner-gateway adapters. No live messages, bookings or referrals were made during development. **Actual cab and loan fulfilment still requires the team's chosen partners, their API details and credentials.** A generic gateway contract is provided below; it must be mapped to the selected vendor's real API, not pointed at an arbitrary vendor endpoint.

## Buyer and builder workflow

After creating a request, the buyer opens **Visit help, permissions and delivery status** on the request card in Saved or the project page. Permissions start off. The buyer independently chooses email, WhatsApp, timed reminders, cab sharing and loan sharing. Cab and loan choices name the configured partner and bind to that partner's identity. Cab consent includes the buyer's actual pickup address. The builder cannot grant permission or substitute a different pickup address.

The buyer can withdraw all choices. A version check prevents an old browser tab from restoring withdrawn choices. Global contact-sharing withdrawal is respected; email also honors T96's request-email unsubscribe. Unrelated permission changes do not cancel an existing cab or duplicate reminders. Permissions are rechecked at dispatch; pending jobs are cancelled when applicable consent or visit details change. Personal addresses and phone numbers are not written into audit notes.

The builder opens **Customer care** on an owned request. They choose email/WhatsApp for a docket or location, request a cab for a confirmed upcoming visit, send a loan referral to the consented partner or ensure the reminder schedule exists. Buttons are unavailable without consent/configuration. A queued action is not shown as delivered or booked. Both parties see provider references and tracked status; unknown/failed actions require attention.

## Real materials, not stand-ins

Dockets include links to currently approved brochures, floor plans, RERA certificates, payment plans and specification documents, plus published unit-price rows or listed banks when requested. Payment plan and Specifications are now optional document kinds in the existing listing editor/storage/review flow. Location messages use the published site address and a map link based on the real pin/address. Missing materials cause an explicit error. Hidden price sheets are not sent; drafts/private supporting documents are excluded. Stable file links retain the existing authorization checks. A WhatsApp docket links to the signed-in request card, where the selected materials can be opened; no public storage ACL is added.

## Delivery and scheduling

`request_care_consents` and `request_care_jobs` are additive SQLAlchemy tables created by startup. No API request sends an external message or books a ride synchronously. Run the separate worker:

```powershell
.\.venv\Scripts\python.exe -m api.care_worker
# Process one scheduling/delivery batch and exit:
.\.venv\Scripts\python.exe -m api.care_worker --once
```

Jobs use request locks, atomic leases, expiry windows and persistent dispatch snapshots. Email (Resend) and partner submissions reuse stable provider idempotency keys and the exact transport payload after a crash. Repeated cab requests for the same active visit do not create a second booking; loan referrals are deduplicated per request/partner. WhatsApp create is not assumed idempotent: a read timeout or a crash after the persistent attempt marker becomes `unknown`, with no automatic second POST. Known connection failures/429 responses can retry. Reconcile unknown submissions in the provider console before making a new manual request.

Reminders target **24 hours and 2 hours before the confirmed slot**, in **Asia/Kolkata**. Morning starts 10:00, afternoon 12:00 and evening 15:00, matching the existing slot definitions. Cab pickup is 45 minutes before that start (09:15, 11:15 or 14:15 IST); full date/time and UTC offset go to the partner. Invalid slots never fall back to a guessed pickup. Only future reminder targets are created. A due reminder expires after a 15-minute delivery window, so restarting an offline worker does not send stale reminders late. Normal delivery timing is subject to the 30-second worker poll and provider latency.

The scheduler catches closure, consent withdrawal and changed visit keys. For an already accepted/confirmed cab it requests real partner cancellation, keeping the original booking active in the UI until cancellation is acknowledged. Cancellation sends only booking/reference data after consent withdrawal. A changed partner configuration cannot silently send cancellation to a new partner; operations must reconcile the old booking. An already transmitted loan referral or message cannot be recalled by withdrawing consent, but new sharing stops.

Email/WhatsApp success starts as `accepted`. Authenticated status polling records provider-reported delivered/read/failed status. Email polling requires a Resend key with email-read permission (`RESEND_STATUS_API_KEY` can be separate from the sending key). With no status-read permission, the UI keeps `accepted` and shows the status-check error rather than inventing delivery. Cab confirmation requires a partner `confirmed` result. A loan `accepted` result means the partner received a referral, not a loan approval or guaranteed callback time. Driver/vehicle/plate details are displayed only if the real partner returns them. Consented confirmation messages can notify the buyer when a partner outcome changes.

## Production connection

1. Complete the T96 email setup, including actual SPF/DKIM verification. The care worker reuses `email.env`.
2. For WhatsApp, register a Twilio WhatsApp sender and get a utility template approved. Its four variables are: `1` buyer name, `2` project name, `3` short assistance summary, `4` signed-in PropClue request URL. Configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM` and `PROPCLUE_WHATSAPP_CARE_TEMPLATE_SID`. The send uses ContentSid/ContentVariables rather than relying on a 24-hour free-form messaging window. Keep provider-side opt-out handling enabled; an API rejection is recorded as failure.
3. Choose the actual cab and loan partners. Implement/map the gateway contract below to their booking/referral/status/cancellation APIs and confirm commercial/billing arrangements. Configure the six `PROPCLUE_*_PARTNER_*` values from `deploy/gcp/care.env.example`. Only configured names are offered; the previous list of unconnected banks and fabricated driver/plate data is not used by React.
4. Put the settings in `/etc/propclue-demo/care.env`, owner `root:propclue-demo`, mode `640`. No credentials belong in React or source control. The updated installer loads this file for API/worker and installs `propclue-demo-care.service`, with the email configuration loaded separately. Deploy the code/web build and restart API/worker after configuration:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl restart propclue-demo-api propclue-demo-care
   sudo systemctl status propclue-demo-care
   ```

5. Use partner sandbox accounts and authorized inboxes/phones first. Verify a real delivered docket, a real booking/reference with the correct pickup date/time, a consented referral, cancellation acknowledgement and scheduled reminders. Provider credentials/DNS access and a selected partner are external prerequisites; local tests are not evidence of a live booking.

## Required partner-gateway contract

The base URL is server configuration, HTTPS only, and is never accepted from a buyer/builder request. Authentication is `Authorization: Bearer <partner token>`. Creation/cancellation includes `Idempotency-Key: propclue-care-<job UUID>` and `client_reference` in JSON. The gateway must persistently deduplicate that key, return the same result on retries and handle actual downstream fulfilment; otherwise do not connect it.

Cab `POST /bookings` receives:

```json
{
  "client_reference": "job-uuid",
  "request_id": 123,
  "project_id": 55,
  "project_name": "Published project name",
  "customer": {"name": "Buyer", "phone": "+91...", "email": "account inbox"},
  "pickup_address": "Address supplied by the buyer",
  "destination_address": "Published project address",
  "destination_coordinates": [12.0, 77.0],
  "passengers": 2,
  "vehicle_type": "Sedan",
  "pickup_at": "2030-01-03T03:45:00+00:00",
  "visit_at": "2030-01-03T04:30:00+00:00",
  "timezone": "Asia/Kolkata",
  "consent": {"version": 1, "recorded_at": "...Z", "partner_key": "bound identity"}
}
```

Response: `{"id":"real-booking-id","status":"pending|confirmed|declined"}`. Optional actual fields: `driver_name`, `driver_phone`, `vehicle`, `plate`, `pickup_at`, `fare_inr`. `GET /bookings/{id}` returns current `pending|confirmed|completed|cancelled|declined` status and actual optional details. `POST /bookings/{id}/cancel` receives only `booking_id` and `client_reference`, returns that booking's `id` plus `pending|cancelled`. A declined/unconfirmed cancellation is surfaced for manual attention; no invented cancellation is applied.

Loan `POST /referrals` receives the common reference/request/project/customer/consent fields, **without pickup address, financial records or extra buyer profile data**. Response: `{"id":"real-referral-id","status":"accepted|contacted|declined"}`. `GET /referrals/{id}` returns current `accepted|contacted|declined|completed` status. IDs must be 1–120 letters, numbers, underscores or hyphens. The selected vendor may need a dedicated adapter for its own payload/authentication; this generic contract is not a claim that a specific unselected vendor supports it directly.

## Validation and boundaries

Automated tests use isolated databases and mocked transports. They cover ownership/consent, stale-tab protection, actual docket content, hidden prices, exact pickup timing, named-partner binding, deduplication, withdrawal, cancellation, reminder timing/expiry, credential outages, email unsubscribe, WhatsApp ambiguous submissions and provider status mapping. React tests cover granting/withdrawing permissions and distinguishing accepted requests from confirmed bookings. No cab was booked, buyer contacted or referral sent during these checks.

Operationally, inspect job references/status in the request cards and service logs. A provider error code does not contain its raw response or buyer details. Failed/unknown jobs need reconciliation rather than blind resubmission. Keep care-job/consent data private in database backups. The legacy Streamlit simulation helpers are restricted to explicit demo mode; production React uses the new worker path.

Official transport references: [Twilio approved WhatsApp templates](https://www.twilio.com/docs/whatsapp/tutorial/send-whatsapp-notification-messages-templates), [Twilio message resource/status](https://www.twilio.com/docs/messaging/api/message-resource), [Resend email API](https://resend.com/docs/api-reference/emails/send-email).
