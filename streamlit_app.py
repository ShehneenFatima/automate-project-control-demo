import hashlib
import hmac
import time
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from layout import render_layout
import project_control
from search import BOT_NAME, load_materials, search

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


# ---------- Data ----------
@st.cache_data(ttl=600)
def get_data() -> pd.DataFrame:
    return load_materials()


if "messages" not in st.session_state:
    st.session_state.messages = []


# ---------- Answers ----------
def item_text(row: pd.Series) -> str:
    return (
        f"**{row['material']}**  \n"
        f"SAP Code: {row['sap_code']}  \n"
        f"Rack: {row['rack']} | Side: {row['side']} | Bin: {row['bin']}  \n"
        f"Physical Qty: {row['phy_qty']} | SAP Qty: {row['sap_qty']} | "
        f"Min: {row['min_qty']} | Max: {row['max_qty']}"
    )


def render_answer(msg: dict, materials: pd.DataFrame):
    kind = msg["kind"]
    if kind in ("chat", "welcome"):
        st.markdown(msg["label"])
        return
    if kind == "none":
        st.markdown(f"Sorry, I couldn't find any item matching **{msg['label']}**.")
        return

    items = materials[materials["sap_code"].isin(msg["sap_codes"])]
    if items.empty:
        st.markdown("No item found.")
        return

    if len(items) == 1:
        st.markdown(item_text(items.iloc[0]))
    else:
        st.markdown(f"Found {len(items)} items:")
        st.dataframe(
            items[["material", "sap_code", "rack", "side", "bin", "phy_qty", "sap_qty", "min_qty", "max_qty"]],
            hide_index=True,
            column_config={
                "material": "Material", "sap_code": "SAP Code", "rack": "Rack", "side": "Side",
                "bin": "Bin", "phy_qty": "Physical Qty", "sap_qty": "SAP Qty", "min_qty": "Min", "max_qty": "Max",
            },
        )

    st.image(render_layout(items[["rack", "side", "bin"]].to_dict("records")), width="stretch")


def answer(prompt: str, materials: pd.DataFrame) -> dict:
    result = search(prompt, materials)
    return {
        "role": "assistant",
        "kind": result.kind,
        "label": result.label,
        "sap_codes": list(result.items["sap_code"]) if not result.items.empty else [],
    }


# ---------- Workspace navigation ----------
project_control.sync()  # save this session's changes and load the latest entries from the database
st.logo(str(LOGO), size="large")
with st.sidebar:
    st.caption("ProjectFlow")
    st.write(f"Logged in as **{st.session_state.user}**")
    page = st.radio(
        "Workspace",
        [
            "Dashboard",
            "Projects",
            "Inquiry tracker",
            "Design & reviews",
            "BOQ",
            "Procurement",
            "Inspection & delivery",
            "Project costs",
            "Finance",
            "Store Assistant",
        ],
        label_visibility="collapsed",
    )
    st.divider()
    if page == "Store Assistant" and st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()
    project_control.backup_controls()
    st.button("Logout", on_click=logout)

if page == "Store Assistant":
    try:
        materials = get_data()
    except FileNotFoundError:
        st.error("Store inventory data is not available in this deployment. Ask an administrator to add the approved materials CSV.")
        st.stop()

    st.title(BOT_NAME)
    st.caption("Engineering Store Assistant")
    with st.chat_message("assistant"):
        render_answer(
            {"kind": "welcome", "label": f"Hello, I'm {BOT_NAME}. How can I help you today?"},
            materials,
        )

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                render_answer(msg, materials)

    if prompt := st.chat_input(f"Message {BOT_NAME}..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.messages.append(answer(prompt, materials))
        st.rerun()
else:
    project_control.render(page)
