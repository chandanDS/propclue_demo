"""Real transport adapters. Partner gateways must implement the documented contract."""
import json
import math
import os
import re
from types import SimpleNamespace
from urllib.parse import quote

import httpx

import transactional_email as mail
import care_services as care


class ProviderError(Exception):
    def __init__(self, code, retry=False, unknown=False, blocked=False):
        self.code, self.retry, self.unknown, self.blocked = code, retry, unknown, blocked
        super().__init__(code)


def json_response(response, *, idempotent):
    if response.status_code >= 400:
        raise ProviderError("provider_http_" + str(response.status_code), retry=response.status_code == 429 or idempotent and response.status_code >= 500,
                            unknown=not idempotent and response.status_code >= 500)
    try:
        value = response.json()
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except ValueError:
        raise ProviderError("provider_response_invalid", retry=idempotent, unknown=not idempotent) from None


def e164(phone):
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    if not re.fullmatch(r"91[6-9]\d{9}", digits):
        raise ProviderError("invalid_buyer_phone")
    return "+" + digits


def send_email(job, dispatch):
    try:
        provider_id = mail.send(SimpleNamespace(id=job.id, recipient=dispatch["recipient"]), dispatch["message"], dispatch.get("unsubscribe_url"))
        return {"id": provider_id, "status": "accepted"}
    except mail.DeliveryError as error:
        raise ProviderError(error.code, retry=error.retry, blocked=error.code in ("email_not_configured", "domain_not_verified")) from None


def send_whatsapp(job, dispatch):
    if not care.whatsapp_ready():
        raise ProviderError("whatsapp_not_configured", blocked=True)
    account = os.getenv("TWILIO_ACCOUNT_SID", "")
    if not re.fullmatch(r"AC[a-fA-F0-9]{32}", account):
        raise ProviderError("invalid_twilio_account", blocked=True)
    sender = os.environ["TWILIO_WHATSAPP_FROM"]
    sender = sender if sender.startswith("whatsapp:") else "whatsapp:" + sender
    if not re.fullmatch(r"whatsapp:\+[1-9]\d{7,14}", sender):
        raise ProviderError("invalid_whatsapp_sender", blocked=True)
    data = {"To": "whatsapp:" + e164(dispatch["recipient"]),
        "From": sender, "ContentSid": os.environ["PROPCLUE_WHATSAPP_CARE_TEMPLATE_SID"],
        "ContentVariables": json.dumps({"1": dispatch["name"][:100], "2": dispatch["project"][:100],
            "3": dispatch["summary"][:700].replace("\n", " "), "4": dispatch["link"]})}
    try:
        response = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json", data=data,
            auth=(account, os.environ["TWILIO_AUTH_TOKEN"]), timeout=20)
    except httpx.ConnectError:
        raise ProviderError("whatsapp_connect_failed", retry=True) from None
    except httpx.HTTPError:
        # Twilio's Messages create endpoint is not assumed to deduplicate POSTs.
        raise ProviderError("whatsapp_submission_unknown", unknown=True) from None
    value = json_response(response, idempotent=False)
    if not re.fullmatch(r"[MS]M[a-fA-F0-9]{32}", str(value.get("sid", ""))):
        raise ProviderError("whatsapp_response_invalid", unknown=True)
    return {"id": value["sid"], "status": "accepted"}


def partner_request(job, dispatch):
    kind = "cab" if job.action == "cancel_cab" else job.action
    config = care.partner(kind)
    if not config["ready"] or config["key"] != job.partner_key:
        raise ProviderError("partner_not_configured", blocked=True)
    route = "bookings" if kind == "cab" else "referrals"
    if job.action == "cancel_cab":
        route += "/" + quote(dispatch["booking_id"], safe="") + "/cancel"
    try:
        response = httpx.post(config["url"] + "/" + route, json=dispatch,
            headers={"Authorization": "Bearer " + config["token"], "Idempotency-Key": "propclue-care-" + job.id}, timeout=20)
    except httpx.HTTPError:
        raise ProviderError("partner_unreachable", retry=True) from None
    value = json_response(response, idempotent=True)
    if not isinstance(value, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", str(value.get("id", ""))):
        raise ProviderError("partner_response_invalid", unknown=True)
    allowed = ("cancelled", "pending") if job.action == "cancel_cab" else ("pending", "confirmed", "declined") if kind == "cab" else ("accepted", "contacted", "declined")
    if value.get("status") not in allowed:
        raise ProviderError("partner_status_invalid", unknown=True)
    # Never pass through arbitrary partner responses, internal errors or secrets.
    return partner_result(value)


def partner_result(value):
    result = {"id": str(value.get("id", ""))[:120], "status": value["status"]}
    for key in ("driver_name", "driver_phone", "vehicle", "plate", "pickup_at"):
        if isinstance(value.get(key), str):
            result[key] = value[key].strip()[:160]
    fare = value.get("fare_inr")
    if type(fare) in (int, float) and math.isfinite(fare) and fare >= 0:
        result["fare_inr"] = fare
    return result


def send(job, dispatch):
    if job.channel == "partner":
        return partner_request(job, dispatch)
    return send_email(job, dispatch) if job.channel == "email" else send_whatsapp(job, dispatch)


def poll(job):
    if job.channel == "email":
        key, _, _ = mail.configuration()
        key = os.getenv("RESEND_STATUS_API_KEY") or key
        url, auth, headers = "https://api.resend.com/emails/" + quote(job.provider_id, safe=""), None, {"Authorization": "Bearer " + key}
    elif job.channel == "whatsapp":
        account = os.environ.get("TWILIO_ACCOUNT_SID", "")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages/{quote(job.provider_id, safe='')}.json"
        auth, headers = (account, os.getenv("TWILIO_AUTH_TOKEN", "")), {}
    else:
        config = care.partner("cab" if job.action in ("cab", "cancel_cab") else "loan")
        if not config["ready"] or config["key"] != job.partner_key:
            raise ProviderError("partner_not_configured", blocked=True)
        route = "bookings" if job.action in ("cab", "cancel_cab") else "referrals"
        url, auth, headers = config["url"] + "/" + route + "/" + quote(job.provider_id, safe=""), None, {"Authorization": "Bearer " + config["token"]}
    try:
        response = httpx.get(url, auth=auth, headers=headers, timeout=20)
    except httpx.HTTPError:
        raise ProviderError("status_check_unavailable", retry=True) from None
    value = json_response(response, idempotent=True)
    if job.channel == "email":
        status = value.get("last_event", "")
        status = status.removeprefix("email.")
        return {"status": "delivered" if status in ("delivered", "opened", "clicked") else "failed" if status in ("bounced", "complained", "failed") else "accepted"}
    if job.channel == "whatsapp":
        status = value.get("status", "")
        return {"status": status if status in ("delivered", "read") else "failed" if status in ("failed", "undelivered", "canceled") else "accepted"}
    if value.get("status") not in ("pending", "confirmed", "completed", "cancelled", "accepted", "contacted", "declined"):
        raise ProviderError("partner_status_invalid", unknown=True)
    return partner_result(value)
