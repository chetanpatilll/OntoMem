from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import current_account, issue

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    display_name: str | None = Field(default=None, max_length=64)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register")
def register(body: Credentials, request: Request):
    st = request.app.state.app
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", body.username):
        raise HTTPException(400, "username may only contain letters, digits, _ . -")
    if st.registrations.blocked(_ip(request)):
        raise HTTPException(429, "too many new accounts from this address - try again later")
    if st.account_by_name(body.username):
        raise HTTPException(409, "username taken")
    st.registrations.hit(_ip(request))
    acc = st.create_account(body.username, body.password, body.display_name)
    return {"token": issue(acc), "account": acc}


@router.post("/login")
def login(body: Credentials, request: Request):
    st = request.app.state.app
    key = f"{_ip(request)}|{body.username.lower()}"
    if st.login_failures.blocked(key):
        raise HTTPException(429, "too many failed attempts - wait 15 minutes")
    acc = st.verify(body.username, body.password)
    if not acc:
        st.login_failures.hit(key)
        raise HTTPException(401, "wrong username or password")
    st.login_failures.clear(key)
    return {"token": issue(acc), "account": acc}


@router.get("/demo-accounts")
def demo_accounts(request: Request):
    from ..state import demo_mode

    if not demo_mode():
        return []
    return [
        {"username": d["username"], "display_name": d["display_name"], "password": d["password"]}
        for d in request.app.state.app.scenarios["demo_users"]
    ]


@router.get("/me")
def me(acc=Depends(current_account)):
    return acc
