"""Sign-up, login, members of an organisation and its audit log."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.common import (
    Page,
    account_key,
    audit,
    counted,
    login_limit,
    signup_limit,
    throttle,
)
from app.api.security import (
    csrf_token,
    current_user,
    hash_password,
    make_token,
    outdated,
    require,
    verify,
)
from app.core import config
from app.db.models import AuditLog, Organisation, User
from app.db.session import get_db

router = APIRouter()
DUMMY_HASH = hash_password("no such user")
Role = Literal["viewer", "analyst", "admin"]


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class NewMember(NewUser):
    role: Role = "viewer"


class MemberChange(BaseModel):
    role: Role | None = None
    active: bool | None = None
    password: str | None = Field(None, min_length=8, max_length=128)


class PasswordChange(BaseModel):
    current: str = Field(max_length=128)
    new: str = Field(min_length=8, max_length=128)


def member(user: User) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role, "active": user.active}


def save_new(db, user: User):
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username already taken") from None


def create_organisation(db, body: NewUser) -> User:
    org = Organisation(name=body.username)
    db.add(org)
    db.flush()
    user = User(username=body.username, password_hash=hash_password(body.password),
                org_id=org.id, role="admin")
    save_new(db, user)
    audit(db, user, "organisation.create", org.id)
    db.commit()
    return user


@router.post("/auth/register", status_code=201, dependencies=[Depends(signup_limit)])
def register(body: NewUser, db=Depends(get_db)):
    """A new sign-up starts its own organisation and is its admin."""
    if not config.ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is closed")
    return {"id": create_organisation(db, body).id}


def signed_in(response: Response, user: User) -> dict:
    """The browser keeps the cookie; API clients can use the token instead."""
    token = make_token(user)
    secure = config.cookie_secure()
    response.set_cookie("session", token, max_age=3600, httponly=True, secure=secure,
                        samesite="strict")
    response.set_cookie("csrf", csrf_token(token), max_age=3600, secure=secure,
                        samesite="strict")
    return {"access_token": token, "token_type": "bearer"}


@router.post("/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie("session")
    response.delete_cookie("csrf")


@router.post("/auth/login", dependencies=[Depends(login_limit)])
def login(response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db=Depends(get_db)):
    failures = account_key(form.username)
    counted(db, failures, 900, add=False, most=5)  # five failures in 15 minutes
    user = db.scalar(select(User).where(User.username == form.username))
    # hash even for unknown names, so timing does not reveal which accounts exist
    stored = user.password_hash if user else DUMMY_HASH
    if not verify(form.password, stored) or not user or not user.active:
        counted(db, failures, 900, add=True, most=5)
        raise HTTPException(401, "Wrong username or password")
    if outdated(user.password_hash):  # upgrade old hashes while we have the password
        user.password_hash = hash_password(form.password)
    audit(db, user, "login")
    db.commit()
    return signed_in(response, user)


@router.get("/me")
def me(user=Depends(current_user), db=Depends(get_db)):
    return {**member(user), "organisation": db.get(Organisation, user.org_id).name}


@router.post("/me/password")
def change_password(body: PasswordChange, response: Response, user=Depends(current_user), db=Depends(get_db)):
    throttle(db, f"password:{user.id}")
    if not verify(body.current, user.password_hash):
        raise HTTPException(403, "The current password is wrong")
    user.password_hash = hash_password(body.new)
    user.token_version += 1  # signs out every other session
    audit(db, user, "password.change")
    db.commit()
    return signed_in(response, user)


@router.get("/members")
def list_members(page: Page = Depends(), user=Depends(require("admin")), db=Depends(get_db)):
    query = select(User).where(User.org_id == user.org_id).order_by(User.id)
    return [member(u) for u in page.rows(db, query)]


@router.post("/members", status_code=201)
def add_member(body: NewMember, user=Depends(require("admin")), db=Depends(get_db)):
    throttle(db, f"member:{user.id}")
    new = User(username=body.username, password_hash=hash_password(body.password),
               org_id=user.org_id, role=body.role)
    save_new(db, new)
    audit(db, user, "member.add", f"{new.id} as {new.role}")
    db.commit()
    return member(new)


@router.patch("/members/{member_id}")
def change_member(member_id: int, body: MemberChange, user=Depends(require("admin")),
                  db=Depends(get_db)):
    # one change at a time per organisation, so two admins cannot remove each other
    db.execute(select(Organisation.id).where(Organisation.id == user.org_id).with_for_update())
    db.refresh(user)
    if not user.active or user.role != "admin":
        raise HTTPException(403, "This needs the admin role")
    target = db.get(User, member_id)
    if not target or target.org_id != user.org_id:
        raise HTTPException(404, "Member not found")
    if body.password and target.id == user.id:
        raise HTTPException(409, "Change your own password with your current one")
    loses_admin = target.role == "admin" and target.active and (
        body.active is False or body.role not in (None, "admin"))
    if loses_admin and db.scalar(select(func.count(User.id)).where(
            User.org_id == user.org_id, User.role == "admin", User.active)) == 1:
        raise HTTPException(409, "An organisation needs at least one admin")
    changes: list[str] = []
    if body.role and body.role != target.role:
        target.role = body.role
        changes.append(body.role)
    if body.active is not None and body.active != target.active:
        target.active = body.active
        changes.append("restored" if body.active else "removed")
    if body.password:
        target.password_hash = hash_password(body.password)
        changes.append("password reset")
    if body.password or body.active is False:
        target.token_version += 1
    if changes:
        audit(db, user, "member.change", f"{target.id}: {', '.join(changes)}")
    db.commit()
    return member(target)


@router.get("/audit")
def audit_log(page: Page = Depends(), user=Depends(require("admin")), db=Depends(get_db)):
    query = select(AuditLog).where(AuditLog.org_id == user.org_id).order_by(AuditLog.id.desc())
    return [{"user_id": a.user_id, "action": a.action, "target": a.target,
             "created_at": a.created_at} for a in page.rows(db, query)]
