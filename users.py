"""Users, roles and page access.

Users are kept in the database (collection "users", one row per login), so admins manage them on the
Users page without editing the app's secrets. Two roles:

* Admin: sees every page and every entry, and can edit or delete anything.
* Employee: sees the pages ticked for them (by default everything except Dashboard and Assign tasks),
  only the leads they entered, sent or are the engineer on, and can only edit or delete what they entered.

Passwords are stored as salted PBKDF2 hashes. A user without a password set here can still log in with a
password listed for the same login name under [users] in the secrets (that is how "sf" works today).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets as pysecrets
from datetime import date

import pandas as pd
import streamlit as st

import db

ADMIN, EMPLOYEE = "Admin", "Employee"
ROLES = [ADMIN, EMPLOYEE]

# Every page in sidebar order. "Users" is only ever shown to admins.
PAGES = ["Dashboard", "Leads", "Assign tasks", "Project Tracker", "Design & reviews", "BOQ", "Procurement",
         "Delivery & testing", "My tasks"]
ADMIN_ONLY_PAGES = ["Users"]
EMPLOYEE_DEFAULT_PAGES = [p for p in PAGES if p not in ("Dashboard", "Assign tasks")]

# Created once, the first time the app runs with this version. Passwords are set on the Users page.
DEFAULT_USERS = [
    ("sf", "Shehneen Fatima", ADMIN),
    ("murad", "Murad Farooq", ADMIN),
    ("asad", "Asad Farooq", ADMIN),
    ("afzaal", "Afzaal", ADMIN),
    ("azeem", "Azeem", EMPLOYEE),
    ("munawar", "Munawar", EMPLOYEE),
    ("aqsa", "Aqsa Niaz", EMPLOYEE),
    ("daud", "Daud Muneer", EMPLOYEE),
    ("zamna", "Zamna Rehman Khan", EMPLOYEE),
]
# Always admin, whatever the database says: can't be demoted, blocked or deleted.
PERMANENT_ADMINS = {"sf"}
_SEED_MARK = "users_seeded_2026_12"
_COLLECTION = "users"
_ITERATIONS = 200_000


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _secret_users() -> dict:
    try:
        return dict(st.secrets.get("users", {}))
    except Exception:  # no secrets file (local runs)
        return {}


def _save(user: dict) -> None:
    db.save_rows({(_COLLECTION, user["username"]): json.dumps(user, sort_keys=True)}, set())


def _seed() -> None:
    """Create the default users once. A marker row makes sure deleted users are not re-created."""
    if any(key == _SEED_MARK for key, _ in db.load_collection("meta")):
        return
    existing = {key for key, _ in db.load_collection(_COLLECTION)}
    for username, name, role in DEFAULT_USERS:
        if username not in existing:
            _save(_new_user(username, name, role))
    db.save_rows({("meta", _SEED_MARK): json.dumps({"date": date.today().isoformat()})}, set())


def _new_user(username: str, name: str, role: str) -> dict:
    return {"username": username, "name": name, "role": role, "pages": None, "active": True,
            "salt": "", "password_hash": "", "created_on": date.today().isoformat()}


def refresh() -> dict:
    """Load all users from the database (once per run)."""
    try:
        _seed()
        registry = {key: json.loads(text) for key, text in db.load_collection(_COLLECTION)}
    except Exception as error:  # database unreachable: keep the last list, or the default people and roles
        st.session_state.pf_users_error = str(error)
        registry = st.session_state.get("pf_users") or {u: _new_user(u, n, r) for u, n, r in DEFAULT_USERS}
    st.session_state.pf_users = registry
    return registry


def _registry() -> dict:
    registry = st.session_state.get("pf_users")
    return registry if registry is not None else refresh()


def get(username: str | None) -> dict | None:
    return _registry().get(username or "")


# ---------------------------------------------------------------------------
# Passwords and login
# ---------------------------------------------------------------------------

def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ITERATIONS).hex()


def set_password(user: dict, password: str) -> None:
    user["salt"] = pysecrets.token_hex(16)
    user["password_hash"] = _hash(password, user["salt"])


def has_password(username: str) -> bool:
    user = get(username)
    return bool(user and user.get("password_hash")) or username in _secret_users()


def check_password(username: str, password: str) -> str | None:
    """The login name if the password is right, else None. Login names are not case-sensitive."""
    username = username.strip().lower()
    user = get(username)
    if user is not None:
        if not user.get("active", True):
            return None
        if user.get("password_hash"):
            return username if hmac.compare_digest(_hash(password, user["salt"]), user["password_hash"]) else None
    expected = {k.lower(): v for k, v in _secret_users().items()}.get(username)
    if expected is not None and hmac.compare_digest(password, str(expected)):
        return username
    return None


def can_login(username: str) -> bool:
    """Still allowed in (for a remembered login): known and not deactivated."""
    if username in PERMANENT_ADMINS and username in {k.lower() for k in _secret_users()}:
        return True
    user = get(username)
    if user is not None:
        return user.get("active", True)
    return username in {k.lower() for k in _secret_users()}


def any_logins() -> bool:
    return bool(_secret_users()) or any(has_password(u) for u in _registry())


# ---------------------------------------------------------------------------
# Roles, names and pages
# ---------------------------------------------------------------------------

def is_admin(username: str | None) -> bool:
    if (username or "").lower() in PERMANENT_ADMINS:
        return True
    user = get(username)
    return bool(user and user.get("role") == ADMIN and user.get("active", True))


def display_name(username: str | None) -> str:
    user = get(username)
    return (user or {}).get("name") or (username or "")


def pages(username: str | None) -> list[str]:
    """Pages this user may open, in sidebar order."""
    if is_admin(username):
        return [*PAGES, *ADMIN_ONLY_PAGES]
    user = get(username) or {}
    allowed = user.get("pages") or EMPLOYEE_DEFAULT_PAGES
    return [p for p in PAGES if p in allowed]


def can_open(username: str | None, page: str) -> bool:
    return page in pages(username)


def people() -> list[str]:
    """Active login names, for choosing who a task is for."""
    names = {u for u, rec in _registry().items() if rec.get("active", True)}
    names |= {k.lower() for k in _secret_users()}
    return sorted(names, key=lambda u: display_name(u).lower())


_TITLES = ("sir ", "mam ", "ma'am ", "madam ", "miss ", "mr ", "mr. ", "ms ", "ms. ", "engr ", "engr. ")


def _norm(text: str) -> str:
    text = " ".join(str(text or "").lower().split())
    for title in _TITLES:
        if text.startswith(title):
            text = text[len(title):]
    return text


def matches(value: str | None, username: str | None) -> bool:
    """Is this name (e.g. "Sir Azeem", "Zamna Rehman") the given user? Used for Lead by / Engineer."""
    value, full = _norm(value), _norm(display_name(username))
    if not value or not username:
        return False
    return value in (full, username.lower()) or full.startswith(value + " ") or value.startswith(full + " ")


# ---------------------------------------------------------------------------
# Users page (admins)
# ---------------------------------------------------------------------------

def _valid_login(name: str) -> bool:
    return bool(name) and all(c.isalnum() or c in "._-" for c in name)


@st.dialog("Add user")
def _add_user_dialog() -> None:
    with st.form("add_user", border=False):
        name = st.text_input("Full name", placeholder="e.g. Zamna Rehman Khan")
        login = st.text_input("Login name", placeholder="e.g. zamna", help="Letters, numbers, dot, dash or underscore")
        role = st.segmented_control("Role", ROLES, default=EMPLOYEE, required=True)
        password = st.text_input("Password", type="password", help="At least 6 characters")
        submitted = st.form_submit_button("Add user", type="primary", icon=":material/person_add:")
    if not submitted:
        return
    login = login.strip().lower()
    if not name.strip() or not _valid_login(login):
        st.error("Enter a full name and a login name (letters, numbers, dot, dash or underscore).")
        return
    if login in _registry():
        st.error(f"The login name **{login}** is already taken.")
        return
    if len(password) < 6:
        st.error("The password needs at least 6 characters.")
        return
    user = _new_user(login, name.strip(), role)
    set_password(user, password)
    _save(user)
    refresh()
    st.session_state.users_notice = f"{user['name']} added. They can log in as **{login}**."
    st.rerun()


def _edit_user(username: str) -> None:
    user = dict(get(username) or {})
    if not user:
        return
    me = st.session_state.get("user")
    locked = username == me or username in PERMANENT_ADMINS  # can't lock yourself or sf out
    with st.form(f"edit_user_{username}", border=True):
        st.markdown(f"**{user['name']}** · login `{username}`")
        name = st.text_input("Full name", value=user["name"])
        left, right = st.columns(2)
        with left:
            role = st.segmented_control("Role", ROLES, default=user.get("role", EMPLOYEE), required=True,
                                        disabled=locked, help="You can't change your own role, or sf's")
        with right:
            active = st.toggle("Can log in", value=user.get("active", True), disabled=locked)
        chosen = st.multiselect("Pages (employees)", PAGES, default=[p for p in PAGES if p in
                                (user.get("pages") or EMPLOYEE_DEFAULT_PAGES)],
                                help="Admins always see every page.")
        password = st.text_input("New password (leave empty to keep the current one)", type="password")
        saved = st.form_submit_button("Save user", type="primary", icon=":material/save:")
    if saved:
        if password and len(password) < 6:
            st.error("The password needs at least 6 characters.")
            return
        if locked:
            role, active = user.get("role", ADMIN), True
        user.update(name=name.strip() or user["name"], role=role, active=active,
                    pages=None if set(chosen) == set(EMPLOYEE_DEFAULT_PAGES) else chosen)
        if password:
            set_password(user, password)
        _save(user)
        refresh()
        st.session_state.users_notice = f"{user['name']} saved." + (" New password set." if password else "")
        st.rerun()
    if not locked:
        with st.popover("Delete user", icon=":material/person_remove:"):
            st.write(f"Delete **{user['name']}**? Their entries stay; they just can't log in. "
                     "To pause access instead, switch off **Can log in**.")
            if st.button("Yes, delete", type="primary", key=f"delete_user_{username}"):
                db.save_rows({}, {(_COLLECTION, username)})
                refresh()
                st.session_state.users_notice = f"{user['name']} deleted."
                st.rerun()


def users_page() -> None:
    me = st.session_state.get("user")
    if not is_admin(me):
        st.error("Only admins can manage users.")
        return
    registry = refresh()
    db_error = st.session_state.pop("pf_users_error", None)
    if db_error:
        st.error(f"Could not load users from the database, so changes here can't be saved right now. {db_error[:200]}")
    title_col, action_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        st.title("Users")
    with action_col:
        with st.container(horizontal_alignment="right"):
            if st.button("Add user", type="primary", icon=":material/person_add:"):
                _add_user_dialog()
    st.write("Who can log in, their role and the pages they see. **Admins** see everything. **Employees** see "
             "only their own leads (entered, sent or assigned to them) and their own tasks, and can edit or "
             "delete only what they entered.")
    notice = st.session_state.pop("users_notice", None)
    if notice:
        st.success(notice)

    rows = []
    for username, user in sorted(registry.items(), key=lambda kv: (kv[1].get("role") != ADMIN, kv[1]["name"])):
        rows.append({
            "Name": user["name"],
            "Login": username,
            "Role": user.get("role", EMPLOYEE),
            "Pages": "All" if user.get("role") == ADMIN else ", ".join(pages(username)),
            "Password": "Set" if has_password(username) else "Not set",
            "Status": "Active" if user.get("active", True) else "Blocked",
        })
    frame = pd.DataFrame(rows)
    missing = int((frame["Password"] == "Not set").sum()) if not frame.empty else 0
    if missing:
        st.warning(f"{missing} user(s) have no password yet, so they can't log in. Select them below and set one.",
                   icon=":material/key_off:")
    event = st.dataframe(frame, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                         key="users_table", column_config={"Pages": st.column_config.TextColumn(width="large")})
    if event.selection.rows:
        _edit_user(rows[event.selection.rows[0]]["Login"])
    else:
        st.caption("Click a user to set their password, role, pages or access.")


# ---------------------------------------------------------------------------
# Change my password (sidebar, everyone)
# ---------------------------------------------------------------------------

def change_password_box() -> None:
    username = st.session_state.get("user")
    with st.popover("Change my password", icon=":material/key:", width="stretch"):
        with st.form("change_password", border=False):
            current = st.text_input("Current password", type="password")
            new = st.text_input("New password", type="password")
            again = st.text_input("Repeat new password", type="password")
            done = st.form_submit_button("Change password", type="primary")
        if not done:
            return
        if check_password(username, current) != username:
            st.error("The current password is not right.")
        elif len(new) < 6 or new != again:
            st.error("The new password needs at least 6 characters, typed the same twice.")
        else:
            user = get(username) or _new_user(username, username, EMPLOYEE)
            set_password(user, new)
            _save(user)
            refresh()
            st.success("Password changed.")
