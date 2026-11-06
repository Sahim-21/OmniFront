"""Licence endpoints, and the checks other endpoints use.

Activating is open without a login while the PC has no valid licence (it comes before the first
account in setup). Once licensed, changing the licence (e.g. entering an upgraded key) needs a
login.
"""

import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from .auth import current_user, get_db
from .errors import ApiError
from .licence import LicenceError, activation_request, fetch_certificate, pc_name

router = APIRouter()

NOT_IN_LICENCE = "{name} isn't included in this PC's licence."


def is_licensed(state):
    return not state.settings.licence_required or state.licence.licence is not None


def domain_allowed(state, domain_id):
    if not state.settings.licence_required:
        return True
    lic = state.licence.licence
    return bool(lic and lic.allows(domain_id))


def require_domain(state, domain):
    """Raises the right error when a domain can't be used under this PC's licence."""
    if not is_licensed(state):
        raise ApiError(403, state.licence.problem or "OmniRAG isn't activated on this PC yet.")
    if not domain_allowed(state, domain.id):
        raise ApiError(403, NOT_IN_LICENCE.format(name=domain.name))


def licence_out(state):
    lic = state.licence.licence
    return {
        "required": state.settings.licence_required,
        "licensed": is_licensed(state),
        "problem": None if lic else state.licence.problem,
        "pcName": pc_name(),
        "licence": None if lic is None else {
            "id": lic.licence_id,
            "customer": lic.customer,
            "domains": list(lic.domains),
            "issued": lic.issued,
        },
    }


def may_change_licence(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """Open while unlicensed (setup); a login is needed to replace a working licence."""
    if request.app.state.licence.licence is not None:
        current_user(request, db)


class KeyBody(BaseModel):
    key: str


class CertificateBody(BaseModel):
    certificate: str


@router.get("/licence")
def get_licence(request: Request):
    return licence_out(request.app.state)


@router.post("/licence/activate", dependencies=[Depends(may_change_licence)])
async def activate(body: KeyBody, request: Request):
    """Online activation: the portal checks the key and the licence's free PC slots."""
    state = request.app.state
    try:
        req = activation_request(body.key, state.licence.pc_id)
        certificate = await fetch_certificate(state.settings.portal_url, req)
        state.licence.install(certificate)
    except LicenceError as exc:
        raise ApiError(400, str(exc))
    return licence_out(state)


@router.post("/licence/request", dependencies=[Depends(may_change_licence)])
def offline_request(body: KeyBody, request: Request):
    """The offline request file: taken to the portal on another device to get an activation file."""
    try:
        return activation_request(body.key, request.app.state.licence.pc_id)
    except LicenceError as exc:
        raise ApiError(400, str(exc))


@router.post("/licence/activation-file", dependencies=[Depends(may_change_licence)])
def install_activation_file(body: CertificateBody, request: Request):
    """Offline activation: the activation file the portal gave for this PC's request."""
    state = request.app.state
    try:
        state.licence.install(body.certificate)
    except LicenceError as exc:
        raise ApiError(400, str(exc))
    return licence_out(state)
