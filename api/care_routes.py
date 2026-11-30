"""Only the buyer can grant or withdraw request-specific delivery/partner permissions."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

import care_services as care
import enquiries
from .deps import db, role

router = APIRouter(prefix="/api")


def own_request(session, user, request_id, lock=True):
    query = select(enquiries.CatalogEnquiry).where(enquiries.CatalogEnquiry.id == request_id)
    request = session.scalar(query.with_for_update() if lock else query)
    if user.role != "buyer" or not request or request.buyer_id != user.id:
        raise HTTPException(404, "Request not found.")
    return request


@router.get("/me/requests/{request_id}/care")
def detail(request_id: int, user=Depends(role("buyer")), session=Depends(db)):
    return care.summary(session, own_request(session, user, request_id, lock=False))


@router.put("/me/requests/{request_id}/care-consent")
def update_consent(request_id: int, body: care.ConsentInput, user=Depends(role("buyer")), session=Depends(db)):
    request = own_request(session, user, request_id)
    care.save_consent(session, request, user, body)
    session.commit()
    return care.summary(session, request)
