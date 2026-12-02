# Administrator-granted roles (P55/P56)

## Sign-up

All public account creation produces a buyer with no builder association. Client-supplied
role, admin flags, company IDs and company names confer no authority, in both normal and
demo mode. The React and legacy sign-up screens no longer offer privileged-role selection.
An existing admin email cannot overwrite that account's role or password; an admin-looking
new email is still a buyer. Roles come from the stored account, never email conventions.

## Admin workflow

An existing signed-in admin opens **Account roles**, searches registered accounts by name
or email, and selects **Change role**. Choose buyer, builder or admin and supply a reason.
A first builder grant requires a company name and creates a private workspace. It never
joins another builder's existing company through a supplied ID. Catalogue project claims
still require staff confirmation. Existing channel-partner accounts retain their roles;
public sign-up no longer creates channel-partner privileges.

The API checks administrator authority again inside a serialized database transaction,
checks the expected previous role, changes the role, revokes all of the target account's
access and refresh sessions, and records an audit event atomically. The target must sign
in again. A self-change clears the admin's browser session. A demoted builder keeps their
workspace association for a possible future admin regrant, but current-role checks prevent
workspace access in the meantime.

Every successful change is recorded in `audit_logs` as `account_role_changed`, including
the authenticated actor ID/name, target ID/name, old/new role, workspace ID, reason and UTC
timestamp. The **Role change history** table shows the latest 100 events; the full history
remains in the database. Denied and stale requests do not change roles or record successful
grants. Account deletion revokes privileges and logs any resulting role removal; role events
are retained with the existing audit-log retention behavior.

Role changes and account deletion share a database guard so concurrent admin demotions
cannot remove every registered admin. The final registered admin must first arrange
another registered admin before demotion or account deletion.

## Listing review

The existing review workflow remains mandatory for builder content edits. An active edit
creates a pending revision. Buyers continue to see the last approved revision; sending a
listing back does not publish the edit. Existing operational switches may hide prices or
stop enquiries/visits immediately, as required by the earlier buyer-controls story.

## Production and initial administration

Normal startup does not generate demo users or privileged identities. Demo reset, demo
builder creation and demo-password activation require explicit demo mode. Demo reset is
not available in production, so it cannot erase the audit trail or create replacement
privileged users there. Existing trusted privileged accounts are preserved.

An empty production database intentionally has no admin. A trusted deployment operator
must provision its first administrator out of band under the organization's controls;
there is no web bootstrap endpoint, email allow-list, or automatic first-user promotion.
The new API never changes an existing account to admin or builder without an existing
administrator's authenticated request.

Endpoints: GET `/api/admin/accounts`, PUT `/api/admin/accounts/{id}/role`, GET
`/api/admin/role-changes`. All require an admin, and writes require the PropClue CSRF header.
The public sign-up schema accepts only name, email and password; legacy extra fields are
ignored and the shared Python account creator also forces the buyer role.

## Verification

`tests/test_account_roles.py` covers buyer-only sign-up with forged fields, admin email
impersonation, non-admin and anonymous denial, audit attribution/timestamps, stale requests,
role-session revocation, last-admin protection, concurrent demotions, production seeding,
demo helper guards and builder edits returning to review. The React account-role tests
exercise sign-up, required grant details, history, rejected changes and self-demotion.
