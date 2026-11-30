"""Worker orchestration: consent checked at dispatch, idempotency, delivery reconciliation."""
import html
import json
import uuid
from datetime import timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, select, update

from database import User
import care_services as care
import care_providers as providers
import transactional_email as mail


def lock_request(session, request_id):
    import enquiries
    return session.scalar(select(enquiries.CatalogEnquiry).where(enquiries.CatalogEnquiry.id == request_id).with_for_update())


def authorize(session, request, job):
    if job.action == "cancel_cab":
        return None
    if job.action == "confirmation":
        payload = json.loads(job.payload_json)
        source = session.get(care.CareJob, payload.get("source_job_id"))
        if source and source.state != payload.get("source_state"):
            raise HTTPException(409, "A newer provider outcome replaced this update.")
        if request.status == "Closed" and payload.get("confirmation_action") != "cancel_cab":
            raise HTTPException(409, "The request closed before this update was delivered.")
    c = care.ensure_permission(session, request, job.action, job.channel, partner_key=job.partner_key)
    if care.consent_snapshot(c, job.action, job.channel) != job.consent_snapshot:
        raise HTTPException(409, "The buyer changed this assistance permission before dispatch.")
    if job.action in ("cab", "reminder") and job.visit_key != care.visit_key(request):
        raise HTTPException(409, "The visit time changed before dispatch.")
    if job.actor_id:
        import enquiries
        if job.actor_id not in {u.id for u in enquiries.builder_users(session, request.builder_key, request.listing_id)}:
            raise HTTPException(403, "The initiating builder no longer owns this project.")
    return c


def prepare(session, request, job, c):
    payload = json.loads(job.payload_json)
    if job.action == "cancel_cab":
        return {"booking_id": payload["booking_id"], "client_reference": job.id}
    user = session.get(User, request.buyer_id)
    if job.channel == "partner":
        common = {"client_reference": job.id, "request_id": request.id, "project_id": request.listing_id,
            "project_name": request.project_name, "customer": {"name": request.contact_name, "phone": providers.e164(request.phone), "email": user.email},
            "consent": {"version": c.version, "recorded_at": c.updated_at.isoformat() + "Z", "partner_key": job.partner_key}}
        if job.action == "cab":
            project = care.public_project(request.listing_id)
            if not project.get("address"):
                raise HTTPException(409, "The project has no published destination address.")
            common.update(pickup_address=c.pickup, destination_address=project["address"],
                destination_coordinates=project.get("point"), passengers=request.visitors, vehicle_type=payload["cab_type"],
                pickup_at=(care.visit_at(request) - timedelta(minutes=45)).replace(tzinfo=timezone.utc).isoformat(),
                visit_at=care.visit_at(request).replace(tzinfo=timezone.utc).isoformat(), timezone="Asia/Kolkata")
        return common
    content = payload.get("content") or {}
    if job.action in ("docket", "location"):
        # A first dispatch uses current approved data, not a stale draft snapshot.
        content = care.materials(request, payload["items"] if job.action == "docket" else ["Location map"])
        payload["content"] = content
        job.payload_json = json.dumps(payload, ensure_ascii=False)
    title = {"docket": "Your project information docket", "location": "Your site visit location", "reminder": "Reminder for your confirmed site visit",
             "confirmation": "Your builder assistance update"}[job.action]
    lines = [f"Hello {user.name},", f"{title}: {request.project_name}."]
    if job.action == "reminder":
        lines.append(f"Visit: {request.visit_date.isoformat()}, {request.visit_slot} (Asia/Kolkata).")
        lines.append("Check your PropClue request for the current visit details.")
    lines.extend(content.get("lines", []))
    link = mail.app_url() + "/me?care_request=" + str(request.id)
    text = "\n\n".join(lines)
    pref = mail.preference(session, user.id)
    human_unsubscribe = mail.app_url() + "/email-preferences?token=" + pref.unsubscribe_token
    one_click = mail.app_url() + "/api/email/unsubscribe/" + pref.unsubscribe_token
    body = "".join("<p>" + html.escape(line) + "</p>" for line in lines)
    for item in content.get("links", []):
        text += f"\n\n{item['label']}: {item['url']}"
        body += f'<p><a href="{html.escape(item["url"], quote=True)}">{html.escape(item["label"])}</a></p>'
    text += "\n\nYour request: " + link + "\n\nStop request-update emails: " + human_unsubscribe
    body += f'<p><a href="{html.escape(link, quote=True)}">Open your request</a></p><hr><p><a href="{html.escape(human_unsubscribe, quote=True)}">Unsubscribe from request emails</a></p>'
    return {"recipient": user.email if job.channel == "email" else request.phone, "name": user.name,
        "project": request.project_name, "summary": title + ". " + " ".join(content.get("lines", []))[:450],
        "link": link, "unsubscribe_url": one_click,
        "message": {"subject": (title + ": " + request.project_name).replace("\r", " ").replace("\n", " ")[:180],
                    "text": text, "html": '<!doctype html><html lang="en"><body><h1>PropClue</h1>' + body + "</body></html>"}}


def normalized_state(job, result):
    state = result["status"]
    if job.action == "cancel_cab":
        return "completed" if state == "cancelled" else "failed" if state in ("declined", "completed") else "accepted"
    return {"pending": "accepted", "declined": "failed", "contacted": "completed"}.get(state, state)


def record_outcome(session, request, job, state, result):
    import enquiries
    previous = job.state
    previous_result = json.loads(job.result_json or "{}")
    job.state, job.updated_at, job.last_error = state, care.now(), ""
    job.result_json = json.dumps({**previous_result, **result}, ensure_ascii=False)
    labels = {"accepted": "Provider accepted the request; final confirmation is pending", "confirmed": "Cab booking confirmed by the partner",
        "delivered": "Delivery reported by the provider", "read": "Read reported by the provider", "completed": "Partner action completed",
        "cancelled": "Partner confirmed cancellation", "failed": "Provider reported a failure"}
    if job.action == "cancel_cab" and state in ("completed", "cancelled"):
        original = session.get(care.CareJob, json.loads(job.payload_json)["original_job_id"])
        if original:
            original.state, original.last_error, original.updated_at = "cancelled", "", care.now()
            original.result_json = json.dumps({**json.loads(original.result_json), "status": "cancelled"})
    elif job.action == "cancel_cab" and state == "failed":
        original = session.get(care.CareJob, json.loads(job.payload_json)["original_job_id"])
        if original:
            original.last_error = "Cancellation was not confirmed. Contact the cab partner using the booking reference."
    trip_changed = job.action == "cab" and state == "confirmed" and any(
        result.get(key) and result.get(key) != previous_result.get(key) for key in ("driver_name", "driver_phone", "vehicle", "plate"))
    if previous != state or trip_changed:
        description = f"{care.ACTION_LABELS[job.action]}: {labels.get(state, state)}. Reference: {job.provider_id or job.id}."
        if job.action == "cab" and state == "confirmed":
            description += " " + " · ".join(str(result[key]) for key in ("driver_name", "driver_phone", "vehicle", "plate") if result.get(key))
        session.add(enquiries.EnquiryEvent(enquiry_id=request.id, actor="system", status_after=request.status, note=description))
        enquiries.notify(session, request.buyer_id, f"{request.project_name}: {care.ACTION_LABELS[job.action]}", description, "profile")
        if job.action in ("cab", "loan", "cancel_cab"):
            c = session.get(care.CareConsent, request.id)
            if c and care.contact_allowed(session, request.buyer_id):
                opts = care.options()
                channel = "email" if c.email and mail.preference(session, request.buyer_id).request_updates and opts["email_ready"] else "whatsapp" if c.whatsapp and opts["whatsapp_ready"] else None
                if channel:
                    import hashlib
                    revision = hashlib.sha256(description.encode()).hexdigest()[:12]
                    key = f"confirmation:{job.id}:{state}:{channel}:{revision}"
                    if not session.scalar(select(care.CareJob.id).where(care.CareJob.request_id == request.id, care.CareJob.dedupe_key == key)):
                        session.add(care.CareJob(request_id=request.id, action="confirmation", channel=channel, dedupe_key=key,
                            consent_version=c.version, consent_snapshot=care.consent_snapshot(c, "confirmation", channel),
                            payload_json=json.dumps({"content": {"lines": [description], "links": []},
                                "source_job_id": job.id, "source_state": state, "confirmation_action": job.action}),
                            expires_at=care.now() + timedelta(hours=23)))


def process_one(factory, job_id):
    timestamp, claim = care.now(), str(uuid.uuid4())
    with factory() as session:
        eligible = or_((care.CareJob.state.in_(["queued", "blocked"])) & (care.CareJob.due_at <= timestamp),
                       (care.CareJob.state == "processing") & (care.CareJob.lease_until < timestamp))
        changed = session.execute(update(care.CareJob).where(care.CareJob.id == job_id, eligible).values(
            state="processing", claim=claim, lease_until=timestamp + timedelta(minutes=3), attempts=care.CareJob.attempts + 1))
        session.commit()
        if changed.rowcount != 1:
            return False
        job = session.get(care.CareJob, job_id)
        request = lock_request(session, job.request_id)
        session.refresh(job)
        if job.claim != claim or job.state != "processing":
            return False
        try:
            if job.expires_at <= care.now():
                job.state, job.last_error = "expired", "The action's send/booking window passed."
            else:
                c = authorize(session, request, job)
                if not json.loads(job.dispatch_json):
                    job.dispatch_json = json.dumps(prepare(session, request, job, c), ensure_ascii=False)
                    # Freeze transport payload before the external call so crash recovery
                    # uses the same provider idempotency key and identical payload.
                    session.commit()
                    request = lock_request(session, request.id)
                    session.refresh(job)
                    if job.claim != claim or job.state != "processing":
                        return False
                    authorize(session, request, job)
                dispatch = json.loads(job.dispatch_json)
                if job.channel == "email" and dispatch["recipient"] != session.get(User, request.buyer_id).email:
                    raise HTTPException(409, "The buyer's account email changed before dispatch.")
                if job.channel == "whatsapp":
                    if dispatch.get("_attempt_started") and not dispatch.get("_safe_retry"):
                        raise providers.ProviderError("whatsapp_previous_submission_unknown", unknown=True)
                    dispatch.update(_attempt_started=True, _safe_retry=False)
                    job.dispatch_json = json.dumps(dispatch, ensure_ascii=False)
                    session.commit()
                    request = lock_request(session, request.id)
                    session.refresh(job)
                    if job.claim != claim or job.state != "processing":
                        return False
                    authorize(session, request, job)
                result = providers.send(job, dispatch)
                job.provider_id = result["id"]
                record_outcome(session, request, job, normalized_state(job, result), result)
                job.due_at = care.now() + timedelta(minutes=1)
            job.claim, job.lease_until = None, None
            session.commit()
        except (HTTPException, providers.ProviderError, mail.DeliveryError) as error:
            if isinstance(error, HTTPException):
                job.state, job.last_error = "blocked" if error.status_code == 503 else "cancelled", str(error.detail)[:200]
                if job.state == "blocked":
                    job.due_at = care.now() + timedelta(minutes=5)
            else:
                job.last_error = error.code
                job.state = "unknown" if getattr(error, "unknown", False) else "blocked" if getattr(error, "blocked", False) else "queued" if error.retry and job.attempts < 8 else "failed"
                job.due_at = care.now() + timedelta(seconds=min(900, 30 * 2 ** min(job.attempts, 5)))
                if job.channel == "whatsapp" and job.state in ("queued", "blocked"):
                    dispatch = json.loads(job.dispatch_json)
                    dispatch["_safe_retry"] = True
                    job.dispatch_json = json.dumps(dispatch, ensure_ascii=False)
            job.claim, job.lease_until, job.updated_at = None, None, care.now()
            if job.state in ("failed", "unknown"):
                import enquiries
                note = f"{care.ACTION_LABELS[job.action]}: {job.state}. Check assistance status and the provider reference before retrying."
                session.add(enquiries.EnquiryEvent(enquiry_id=request.id, actor="system", status_after=request.status, note=note))
                enquiries.notify(session, request.buyer_id, f"{request.project_name}: assistance needs attention", note, "profile")
                if job.actor_id:
                    enquiries.notify(session, job.actor_id, "Customer-care action needs attention", note, "builder-enquiries")
            session.commit()
    return True


def synchronize(factory):
    import enquiries
    with factory() as session:
        requests = session.scalars(select(enquiries.CatalogEnquiry).join(care.CareConsent,
            care.CareConsent.request_id == enquiries.CatalogEnquiry.id).with_for_update(skip_locked=True)).all()
        for request in requests:
            care.cancel_stale(session, request)
            care.schedule_reminders(session, request)
        session.commit()


def poll_one(factory, job_id):
    with factory() as session:
        job = session.get(care.CareJob, job_id)
        request = lock_request(session, job.request_id)
        session.refresh(job)
        if job.state not in ("accepted", "confirmed") or job.due_at > care.now():
            return
        if job.created_at + timedelta(days=2) < care.now():
            job.state, job.last_error = "unknown", "Final provider outcome was not received. Check the provider reference."
        else:
            try:
                result = providers.poll(job)
                record_outcome(session, request, job, normalized_state(job, result), result)
            except (providers.ProviderError, mail.DeliveryError) as error:
                job.last_error = error.code
        job.due_at = care.now() + timedelta(minutes=2)
        job.updated_at = care.now()
        session.commit()


def run_batch(factory):
    synchronize(factory)
    with factory() as session:
        ids = session.scalars(select(care.CareJob.id).where(or_(
            (care.CareJob.state.in_(["queued", "blocked"])) & (care.CareJob.due_at <= care.now()),
            (care.CareJob.state == "processing") & (care.CareJob.lease_until < care.now())))
            .order_by(care.CareJob.due_at).limit(40)).all()
    for job_id in ids:
        process_one(factory, job_id)
    with factory() as session:
        pending = session.scalars(select(care.CareJob.id).where(care.CareJob.state.in_(["accepted", "confirmed"]),
            care.CareJob.due_at <= care.now()).limit(40)).all()
    for job_id in pending:
        poll_one(factory, job_id)
    return len(ids)
