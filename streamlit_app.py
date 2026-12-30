import hashlib
import hmac
import time
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

import project_control
import tasks

# After an update the server can keep an older copy of project_control in memory;
# reload it if it does not know about tasks yet.
if "tasks" not in project_control._INITIAL_DATA:
    import importlib
    importlib.reload(project_control)
    importlib.reload(tasks)

st.set_page_config(page_title="Automate ProjectFlow", page_icon=":material/account_tree:", layout="wide")

LOGO = Path(__file__).parent / "assets" / "automate_logo.png"


# ---------- Small UI fixes ----------
# 1) Clicking anywhere on an input box puts the cursor inside it.
# 2) No blinking text cursor on plain text (titles, messages) - only in input boxes.
st.html(
    """
<style>
body, p, h1, h2, h3, span, div {caret-color: transparent;}
input, textarea {caret-color: auto !important;}
div[data-testid="stTextInputRootElement"] {align-items: center; cursor: text;}
div[data-testid="stTextInputRootElement"] input {height: 100%; box-sizing: border-box;}
div[data-testid="stChatInput"] {cursor: text;}
/* Less empty space above the page content */
div[data-testid="stMainBlockContainer"] {padding-top: 2.5rem; padding-bottom: 1.5rem;}
</style>
<script>
if (!window.__ptFocusFix) {
  window.__ptFocusFix = true;
  document.addEventListener("mousedown", (e) => {
    if (e.target.closest("input, textarea, button")) return;
    const box = e.target.closest('[data-testid="stChatInput"], [data-testid="stTextInputRootElement"]');
    const field = box && box.querySelector("textarea, input");
    if (field) { e.preventDefault(); field.focus(); }
  }, true);
}
</script>
""",
    unsafe_allow_javascript=True,
)


# ---------- Login ----------
# Login is remembered in a signed browser cookie, so reloading the page keeps the
# user signed in. Only the Logout button signs out.
COOKIE = "pt_auth"
SESSION_DAYS = 7


def configured_users() -> dict:
    try:
        return st.secrets.get("users", {})
    except StreamlitSecretNotFoundError:
        return {}


def _signing_key() -> bytes:
    users = configured_users()
    base = st.secrets.get("cookie_secret", "") or "|".join(f"{u}:{p}" for u, p in sorted(users.items()))
    return hashlib.sha256(("product-tracker|" + base).encode()).digest()


def make_token(user: str) -> str:
    expires = int(time.time()) + SESSION_DAYS * 86400
    payload = f"{user}|{expires}"
    sig = hmac.new(_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def read_token(token: str) -> str | None:
    try:
        user, expires, sig = token.rsplit("|", 2)
    except (AttributeError, ValueError):
        return None
    good = hmac.new(_signing_key(), f"{user}|{expires}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, good) or int(expires) < time.time():
        return None
    return user if user in configured_users() else None


def set_cookie(value: str, max_age: int):
    st.html(
        f"<script>document.cookie = '{COOKIE}={value}; path=/; max-age={max_age}; SameSite=Lax';</script>",
        unsafe_allow_javascript=True,
    )


def logout():
    st.session_state.clear()
    st.session_state.logged_out = True  # ignore the old cookie for the rest of this session


def check_login() -> bool:
    ss = st.session_state
    if ss.get("user"):
        return True

    if ss.get("logged_out"):
        set_cookie("", 0)  # delete the cookie in the browser
    else:
        user = read_token(st.context.cookies.get(COOKIE, ""))
        if user:
            ss.user = user
            return True

    users = configured_users()
    st.space("large")
    with st.container(horizontal_alignment="center"):
        with st.container(width=420, border=True):
            st.image(str(LOGO), width=220)
            st.subheader("ProjectFlow")
            st.caption("Inquiry-to-delivery project control")
            if not users:
                st.error("Login is not configured. Add authorized accounts under [users] in Streamlit Secrets.")
                return False
            with st.form("login", border=False):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Login", type="primary", width="stretch")
            if submitted:
                expected = users.get(username.strip())
                if expected and hmac.compare_digest(password, str(expected)):
                    ss.user = username.strip()
                    ss.pop("logged_out", None)
                    ss.new_login = True
                    st.rerun()
                else:
                    st.error("Incorrect username or password.")
    return False


if not check_login():
    st.stop()

if st.session_state.pop("new_login", False):
    set_cookie(make_token(st.session_state.user), SESSION_DAYS * 86400)


# ---------- Workspace navigation ----------
project_control.sync()  # save this session's changes and load the latest entries from the database
st.logo(str(LOGO.with_name("automate_logo_sidebar.png")), size="large")
with st.sidebar:
    st.caption("ProjectFlow")
    st.write(f"Logged in as **{tasks.display_name(st.session_state.user)}**")
    open_tasks = tasks.open_count(st.session_state.user)
    if open_tasks:
        st.caption(f":material/assignment: {open_tasks} open task{'s' if open_tasks != 1 else ''} in **My tasks**")
    page = st.radio(
        "Workspace",
        [
            "Dashboard",
            "Leads",
            *(["Assign tasks"] if tasks.is_manager(st.session_state.user) else []),
            "Project Tracker",
            "Design & reviews",
            "BOQ",
            "Procurement",
            "Delivery & testing",
            "My tasks",
        ],
        label_visibility="collapsed",
    )
    st.divider()
    project_control.backup_controls()
    st.button("Logout", on_click=logout)

project_control.render(page)
