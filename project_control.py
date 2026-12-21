"""Demo project lifecycle views for Automate ProjectFlow."""

from __future__ import annotations

import base64
import io
import json
import uuid
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import db


_INITIAL_DATA = {
    "projects": [],
    "procurement": [],
    "transactions": [],
    "findings": [],
    "design_items": [],
    "boq": [],
    "expenses": [],
    "lifecycle": {},
    "activity": [],
}

# Industrial clients in Pakistan that buy engineering, automation, electrical and
# inspection services. Users can still type a customer that is not listed.
_PAKISTAN_CLIENTS = [
    # Food & beverage
    "PepsiCo Pakistan", "Nestlé Pakistan", "Coca-Cola Icecek Pakistan", "Unilever Pakistan",
    "FrieslandCampina Engro Pakistan", "National Foods", "Shan Foods", "English Biscuit Manufacturers (EBM)",
    "Continental Biscuits (LU)", "Murree Brewery", "Tetra Pak Pakistan", "Packages Limited",
    # Fertilizer & chemicals
    "Fauji Fertilizer Company (FFC)", "Engro Fertilizers", "Fatima Fertilizer", "Fauji Fertilizer Bin Qasim (FFBL)",
    "Engro Polymer & Chemicals", "Lucky Core Industries (ICI Pakistan)", "Descon Engineering",
    # Cement & steel
    "Lucky Cement", "DG Khan Cement", "Bestway Cement", "Maple Leaf Cement", "Fauji Cement",
    "Cherat Cement", "Pakistan Steel Mills", "Amreli Steels", "Agha Steel Industries", "Mughal Iron & Steel",
    # Automotive & engineering
    "Honda Atlas Cars", "Atlas Honda", "Indus Motor Company", "Pak Suzuki Motor", "Millat Tractors",
    "Al-Ghazi Tractors", "Hyundai Nishat Motor", "Agriauto Industries",
    # Textile
    "Interloop", "Nishat Mills", "Gul Ahmed Textile Mills", "Sapphire Textile Mills", "Crescent Textile Mills",
    "Kohinoor Textile Mills", "Artistic Milliners",
    # Oil, gas & refining
    "OGDCL", "Pakistan Petroleum (PPL)", "Mari Energies", "PARCO", "Attock Refinery", "National Refinery",
    "Pakistan Refinery", "Cnergyico", "Sui Northern Gas (SNGPL)", "Sui Southern Gas (SSGC)", "Pakistan State Oil (PSO)",
    # Power & utilities
    "K-Electric", "NTDC", "WAPDA", "LESCO", "IESCO", "FESCO", "MEPCO", "GEPCO", "PESCO",
    "Hub Power Company (HUBCO)", "Kot Addu Power (KAPCO)", "Engro Powergen", "Nishat Power",
    # Pharma
    "Getz Pharma", "The Searle Company", "GlaxoSmithKline Pakistan", "Abbott Laboratories Pakistan",
    "Ferozsons Laboratories",
]

_HEALTH_OPTIONS = ["On track", "Needs attention", "At risk"]
_INQUIRY_NATURE = [
    "Turnkey project (design, supply, install, commission)",
    "Supply only",
    "Supply & installation",
    "Design & engineering",
    "Automation / PLC-SCADA",
    "Electrical panels",
    "Retrofit / upgrade",
    "Inspection & testing",
    "Maintenance / AMC",
    "Service call / troubleshooting",
    "Consultancy",
    "Spare parts",
]
_COMMENT_FIELDS = [
    ("project", "Project"),
    ("customer", "Customer"),
    ("nature", "Nature of inquiry"),
    ("stage", "Stage"),
    ("progress", "Progress"),
    ("target_delivery", "Target delivery"),
    ("health", "Health"),
]
_PROGRESS_OPTIONS = list(range(0, 101, 5))

def _data() -> dict:
    if "projectflow_demo_data" not in st.session_state:
        st.session_state.projectflow_demo_data = deepcopy(_INITIAL_DATA)
    data = st.session_state.projectflow_demo_data
    for key, value in _INITIAL_DATA.items():  # sessions started on an older version
        data.setdefault(key, deepcopy(value))
    return data


def _log(message: str) -> None:
    _data().setdefault("activity", []).append({"date": date.today(), "event": message})


def _notify(message: str) -> None:
    st.session_state.projectflow_notice = message
    _log(message)
    _save_changes()
    st.rerun()


# ---------------------------------------------------------------------------
# Database sync: every entry is one row; only changed entries are written
# ---------------------------------------------------------------------------

_LIST_COLLECTIONS = ["projects", "procurement", "transactions", "findings", "design_items", "boq", "expenses", "activity"]


def _iter_attachments(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "attachments" and isinstance(item, list):
                yield from (a for a in item if isinstance(a, dict))
            else:
                yield from _iter_attachments(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_attachments(item)


def _store_inline_attachments(data: dict) -> None:
    """Move file contents kept in memory (older sessions, backups) into the database."""
    for attachment in _iter_attachments(data):
        if "data" in attachment:
            attachment["id"] = db.save_attachment(
                attachment["name"], attachment.get("type"), attachment.get("size", 0), attachment.pop("data")
            )


def _record_rows(data: dict) -> dict:
    _store_inline_attachments(data)
    rows = {}
    for collection in _LIST_COLLECTIONS:
        for row in data.get(collection, []):
            row.setdefault("id", uuid.uuid4().hex)
            rows[(collection, str(row["id"]))] = json.dumps(_to_json(row), sort_keys=True)
    for project_id, record in data.get("lifecycle", {}).items():
        rows[("lifecycle", str(project_id))] = json.dumps(_to_json(record), sort_keys=True)
    return rows


def _save_changes() -> None:
    data = st.session_state.get("projectflow_demo_data")
    if data is None:
        return
    rows = _record_rows(data)
    snapshot = st.session_state.get("projectflow_snapshot", {})
    changed = {key: value for key, value in rows.items() if snapshot.get(key) != value}
    removed = set(snapshot) - set(rows)
    if changed or removed:
        db.save_rows(changed, removed)
    st.session_state.projectflow_snapshot = rows


def _load() -> None:
    data = deepcopy(_INITIAL_DATA)
    for collection, key, text in db.load_rows():
        value = _from_json(json.loads(text))
        if collection == "lifecycle":
            data["lifecycle"][int(key)] = value
        elif collection in data:
            data[collection].append(value)
    st.session_state.projectflow_demo_data = data
    st.session_state.projectflow_snapshot = _record_rows(data)
    _merge_old_boq_approval(data)  # saved on the next sync


def _merge_old_boq_approval(data: dict) -> None:
    """The separate "BOQ approval" stage was folded into the BOQ stage's Approved by field."""
    for project_id, stages in data["lifecycle"].items():
        old = stages.pop("boq_approval", None)
        if not old:
            continue
        boq = stages.setdefault("boq", {})
        if old.get("person") and not boq.get("approved_by"):
            boq["approved_by"] = old["person"]
        if old.get("notes"):
            boq["notes"] = "\n".join(n for n in (boq.get("notes", ""), f"BOQ approval: {old['notes']}") if n)
        boq.setdefault("attachments", []).extend(old.get("attachments", []))
        _sync_project_progress(project_id)


def sync() -> bool:
    """Save this session's changes, then load everyone's latest entries. Call once per run."""
    try:
        _save_changes()
        _load()
        return True
    except Exception as error:  # keep the app usable if the database is unreachable
        st.session_state.projectflow_db_error = str(error)
        _data()
        return False


def _saved_projects() -> list[dict]:
    return [row for row in _data()["projects"] if row.get("saved")]


def _project_picker(label: str, key: str, current: str = "") -> str:
    names = _with_current([row["project"] for row in _saved_projects()], current if current != "—" else "")
    choice = st.selectbox(label, names, index=names.index(current) if current in names else None,
                          placeholder="Select a project (optional)", key=key)
    return choice or ""


def _money(amount: float) -> str:
    return f"PKR {abs(amount):,.0f}"


def _delivery_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%d %b %Y").date()


def _next_project_id() -> int:
    return max((row["id"] for row in _data()["projects"]), default=0) + 1


def _field_key(project_id: int, field: str) -> str:
    return f"project_{project_id}_{field}"


def _add_project_row() -> None:
    _data()["projects"].append(
        {
            "id": _next_project_id(),
            "project": "",
            "customer": "",
            "nature": "",
            "stage": _PROJECT_STAGES[0],
            "progress": 0,
            "target_delivery": date.today(),
            "health": _HEALTH_OPTIONS[0],
            "comments": {},
            "saved": False,
        }
    )


_ROW_FIELDS = ["project", "customer", "nature", "stage", "progress", "target_delivery", "health"]


def _editing() -> set:
    return st.session_state.setdefault("projectflow_editing", set())


def _clear_row_widgets(project_id: int) -> None:
    """Forget a row's edit widgets so the next edit starts from the saved values."""
    names = [*_ROW_FIELDS, *(f"comment_{field}" for field, _ in _COMMENT_FIELDS), "comment_new_field", "comment_new_text"]
    for name in names:
        st.session_state.pop(_field_key(project_id, name), None)


def _start_edit(project_id: int) -> None:
    _clear_row_widgets(project_id)
    _editing().add(project_id)


def _cancel_edit(project_id: int) -> None:
    _clear_row_widgets(project_id)
    _editing().discard(project_id)


def _draft_values(project_id: int) -> dict:
    """Current (possibly unsaved) values of a row's widgets."""
    get = lambda field: st.session_state.get(_field_key(project_id, field))
    comments = {field: str(get(f"comment_{field}") or "").strip() for field, _ in _COMMENT_FIELDS}
    new_field, new_text = get("comment_new_field"), str(get("comment_new_text") or "").strip()
    if new_field and new_text:
        comments[new_field] = new_text
    return {
        "project": str(get("project") or "").strip(),
        "customer": str(get("customer") or "").strip(),
        "nature": str(get("nature") or "").strip(),
        "stage": str(get("stage") or "").strip(),
        "progress": get("progress"),
        "target_delivery": get("target_delivery"),
        "health": get("health"),
        "comments": {field: text for field, text in comments.items() if text},
    }


def _save_project_row(project_id: int) -> None:
    row = next((r for r in _data()["projects"] if r["id"] == project_id), None)
    if row is None:
        return
    draft = _draft_values(project_id)
    missing = [field for field in ("project", "customer", "stage") if not draft[field]]
    if missing:
        st.session_state.projectflow_error = "Enter the " + ", ".join(missing) + " before saving."
        return
    row.update(draft)
    row["saved"] = True
    _clear_row_widgets(project_id)
    _editing().discard(project_id)
    st.session_state.projectflow_notice = f"{row['project']} saved."
    _log(f"Project saved · {row['project']} · {row['customer']}")


def _delete_project(project_id: int) -> None:
    projects = _data()["projects"]
    row = next((r for r in projects if r["id"] == project_id), None)
    if row is None:
        return
    projects.remove(row)
    data = _data()
    data["lifecycle"].pop(project_id, None)
    data["design_items"] = [i for i in data["design_items"] if i["project_id"] != project_id]
    data["boq"] = [l for l in data["boq"] if l["project_id"] != project_id]
    data["expenses"] = [e for e in data["expenses"] if e.get("project_id") != project_id]
    _editing().discard(project_id)
    st.session_state.projectflow_notice = f"{row['project'] or 'Blank project row'} deleted."
    if row.get("saved"):
        _log(f"Project deleted · {row['project']}")


def _with_current(options: list, current) -> list:
    return options if current in options or current in (None, "") else [*options, current]


_ROW_WIDTHS = [2.3, 2.1, 2.1, 2.0, 0.9, 1.4, 1.5, 2.2]
_HEALTH_BADGES = {"On track": "green", "Needs attention": "orange", "At risk": "red"}


def _merged_options(base: list[str], extra) -> list[str]:
    """Base options first, then any extra values users have saved, without duplicates."""
    return list(dict.fromkeys([*base, *sorted(v for v in extra if v)]))


def _stored_values(row: dict) -> dict:
    stored = {k: row[k] for k in ("project", "customer", "stage", "progress", "health")}
    stored["nature"] = row.get("nature", "")
    stored["target_delivery"] = _delivery_date(row["target_delivery"])
    stored["comments"] = row.get("comments", {})
    return stored


def _comments_popover(row: dict, editing: bool) -> None:
    pid = row["id"]
    saved_comments = row.get("comments", {})
    labels = dict(_COMMENT_FIELDS)
    with st.popover(
        str(len(saved_comments)) if saved_comments else "",
        icon=":material/comment:",
        help="Comments on this row",
        key=f"project_{pid}_comments",
    ):
        st.markdown(f"**Comments · {row['project'] or 'New project'}**")
        if not editing:
            for field, text in saved_comments.items():
                st.markdown(f"**{labels.get(field, field)}**")
                st.write(text)
            if not saved_comments:
                st.caption("No comments yet.")
            st.caption("Click the edit button on the row to add or change comments.")
            return
        for field, text in saved_comments.items():
            st.text_area(labels.get(field, field), value=text, height=80, key=_field_key(pid, f"comment_{field}"),
                         help="Clear the text and save to remove this comment.")
        free = [field for field, _ in _COMMENT_FIELDS if field not in saved_comments]
        if free:
            st.markdown("**Add a comment**")
            st.selectbox("On column", free, index=None, format_func=labels.get,
                         placeholder="Choose a column", key=_field_key(pid, "comment_new_field"))
            st.text_area("Comment", height=80, key=_field_key(pid, "comment_new_text"))
        st.caption("Click save on the row to keep comments.")


def _project_view_row(row: dict) -> None:
    pid = row["id"]
    cols = st.columns(_ROW_WIDTHS, vertical_alignment="center")
    cols[0].markdown(f"**{row['project']}**")
    cols[1].write(row["customer"])
    cols[2].write(row.get("nature") or "—")
    cols[3].write(row["stage"])
    cols[4].write(f"{row['progress']}%")
    cols[5].write(_delivery_date(row["target_delivery"]).strftime("%d %b %Y"))
    cols[6].markdown(f":{_HEALTH_BADGES.get(row['health'], 'gray')}-badge[{row['health']}]")
    with cols[7].container(horizontal=True, gap="small"):
        _comments_popover(row, editing=False)
        st.button("", icon=":material/edit:", key=f"project_{pid}_edit", help="Edit this project",
                  on_click=_start_edit, args=(pid,))
        st.button("", icon=":material/delete:", key=f"project_{pid}_delete", help="Delete this project",
                  on_click=_delete_project, args=(pid,))


def _project_edit_row(row: dict, project_names: list, customers: list, natures: list, stages: list) -> None:
    pid = row["id"]
    cols = st.columns(_ROW_WIDTHS, vertical_alignment="center")
    common = {"label_visibility": "collapsed"}

    def choice(col, label, options, current, placeholder, field):
        options = _with_current(options, current)
        col.selectbox(label, options, index=options.index(current) if current else None,
                      placeholder=placeholder, accept_new_options=True, key=_field_key(pid, field), **common)

    choice(cols[0], "Project", project_names, row["project"], "Select or type a project", "project")
    choice(cols[1], "Customer", customers, row["customer"], "Select or type a customer", "customer")
    choice(cols[2], "Nature of inquiry", natures, row.get("nature", ""), "Select or type", "nature")
    choice(cols[3], "Stage", stages, row["stage"], "Select or type a stage", "stage")
    progress_options = sorted(_with_current(_PROGRESS_OPTIONS, row["progress"]))
    cols[4].selectbox("Progress", progress_options, index=progress_options.index(row["progress"]),
                      format_func=lambda v: f"{v}%", key=_field_key(pid, "progress"), **common)
    cols[5].date_input("Target delivery", _delivery_date(row["target_delivery"]), format="DD/MM/YYYY",
                       key=_field_key(pid, "target_delivery"), **common)
    cols[6].selectbox("Health", _HEALTH_OPTIONS,
                      index=_HEALTH_OPTIONS.index(row["health"]) if row["health"] in _HEALTH_OPTIONS else 0,
                      key=_field_key(pid, "health"), **common)
    with cols[7].container(horizontal=True, gap="small"):
        _comments_popover(row, editing=True)
        dirty = not row["saved"] or _draft_values(pid) != _stored_values(row)
        st.button("", icon=":material/save:", key=f"project_{pid}_save",
                  help="Save changes" if dirty else "No unsaved changes",
                  type="primary" if dirty else "secondary", on_click=_save_project_row, args=(pid,))
        if row["saved"]:
            st.button("", icon=":material/close:", key=f"project_{pid}_cancel", help="Cancel editing",
                      on_click=_cancel_edit, args=(pid,))
        else:
            st.button("", icon=":material/delete:", key=f"project_{pid}_delete", help="Discard this new row",
                      on_click=_delete_project, args=(pid,))


def _project_editor_rows() -> None:
    projects = _data()["projects"]
    saved = [r for r in projects if r["saved"]]
    project_names = sorted({r["project"] for r in saved if r["project"]})
    customers = _merged_options(sorted(_PAKISTAN_CLIENTS), {r["customer"] for r in saved})
    natures = _merged_options(_INQUIRY_NATURE, {r.get("nature", "") for r in saved})
    stages = _merged_options(_PROJECT_STAGES, {r["stage"] for r in saved})

    header = st.columns(_ROW_WIDTHS, vertical_alignment="bottom")
    labels = ["Project", "Customer", "Nature of inquiry", "Stage", "Progress", "Target delivery", "Health", ""]
    for col, label in zip(header, labels):
        col.markdown(f"**{label}**")

    if not projects:
        st.info("No projects yet. Use **Add new project** to create one.")
        return

    editing = _editing()
    for row in projects:
        if not row["saved"] or row["id"] in editing:
            _project_edit_row(row, project_names, customers, natures, stages)
        else:
            _project_view_row(row)


def _comment_summary(comments: dict) -> str:
    labels = dict(_COMMENT_FIELDS)
    return " · ".join(f"{labels[field]}: {text}" for field, text in comments.items() if text)


def _project_status_table() -> None:
    rows = [
        {
            "Project": project["project"],
            "Customer": project["customer"],
            "Nature of inquiry": project.get("nature") or "—",
            "Stage": project["stage"],
            "Progress": f"{project['progress']}%",
            "Target delivery": _delivery_date(project["target_delivery"]).strftime("%d %b %Y"),
            "Health": project["health"],
            "Comments": _comment_summary(project.get("comments", {})),
        }
        for project in _data()["projects"]
        if project["saved"]
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _delete_purchase(purchase_id: str) -> None:
    rows = _data()["procurement"]
    row = next((r for r in rows if str(r.get("id")) == purchase_id), None)
    if row is None:
        return
    rows.remove(row)
    for file in row.get("attachments", []):
        if file.get("id"):
            db.delete_attachment(file["id"])
    st.session_state.projectflow_notice = f"Purchase request deleted · {row['item']}"
    _log(f"Purchase request deleted · {row['item']}")
    _save_changes()


def _procurement_table() -> None:
    rows = _data()["procurement"]
    if not rows:
        st.info("No purchase orders or requests yet. Add one below.")
        return
    _entry_rows(
        rows,
        [
            ("Project", lambda r: r.get("project")),
            ("Item", lambda r: r["item"]),
            ("Supplier", lambda r: r["supplier"]),
            ("PO / request no.", lambda r: r["po"]),
            ("Expected", lambda r: r["due"]),
            ("Value", lambda r: _money(r["value"])),
            ("Approved by", lambda r: (r.get("approved_by") or "") + (f"  \n:gray[{_date_text(r['approved_on'])}]"
                                                                       if r.get("approved_by") and r.get("approved_on") else "")),
            ("Received by", lambda r: r.get("receiver")),
            ("Status", lambda r: r["status"]),
            ("Files", lambda r: str(len(r["attachments"])) if r.get("attachments") else None),
        ],
        [1.5, 1.9, 1.5, 1.2, 1.1, 1.1, 1.3, 1.1, 1.5, 0.5],
        _edit_purchase,
        "purchase",
        on_delete=_delete_purchase,
        describe=lambda r: r["item"] + (f" ({r['po']})" if r.get("po") else ""),
    )
    with_files = [row for row in rows if row.get("attachments")]
    if with_files:
        with st.expander(f"Purchase documents ({sum(len(r['attachments']) for r in with_files)})",
                         icon=":material/description:"):
            for index, row in enumerate(rows):
                if row.get("attachments"):
                    st.markdown(f"**{row['item']}**" + (f" · {row['po']}" if row.get("po") else ""))
                    _attachment_list(row["attachments"], f"purchase_files_{row.get('id', index)}")


def _finance_table() -> None:
    rows = _data()["transactions"]
    if not rows:
        st.info("No transactions yet. Record one below.")
        return
    _entry_rows(
        rows,
        [
            ("Project", lambda r: r.get("project")),
            ("Transaction", lambda r: r["type"]),
            ("Payer / payee", lambda r: r["party"]),
            ("Reference", lambda r: r["reference"]),
            ("Date / due", lambda r: r["date"]),
            ("Amount", lambda r: ("+" if r["amount"] > 0 else "−") + _money(r["amount"])),
            ("Status", lambda r: r["status"]),
        ],
        [1.6, 1.5, 1.8, 1.8, 1.2, 1.3, 1.4],
        _edit_transaction,
        "transaction",
    )


def _pending_approvals() -> list[dict]:
    pending = [
        {"Item": f"Purchase request · {row['item']}", "Project": row.get("project") or "—", "Status": row["status"]}
        for row in _data()["procurement"]
        if row["status"] == "Request pending approval"
    ]
    names = {row["id"]: row["project"] for row in _data()["projects"]}
    pending += [
        {"Item": f"Design · {row['name']}", "Project": names.get(row["project_id"], "—"), "Status": row["status"]}
        for row in _data()["design_items"]
        if row["status"] == "Under review"
    ]
    return pending


def _dashboard() -> None:
    st.caption(date.today().strftime("%A, %d %B %Y").upper())
    st.title("Project portfolio")
    st.write("Management overview of engineering work, procurement, delivery, and cash flow.")

    projects = _saved_projects()
    procurement = _data()["procurement"]
    transactions = _data()["transactions"]
    on_track = sum(row["health"] == "On track" for row in projects)
    watch_items = sum(row["status"] in {"Overdue", "In transit", "Awaiting delivery"} for row in procurement)
    pending = _pending_approvals()
    outstanding = sum(
        row["amount"]
        for row in transactions
        if row["type"] == "Customer invoice" and row["status"] not in {"Received", "Paid"}
    )

    metrics = st.columns(4)
    metrics[0].metric("Active projects", str(len(projects)), f"{on_track} on track" if projects else None)
    metrics[1].metric("Open approvals", str(len(pending)))
    metrics[2].metric("Procurement watch", str(watch_items))
    metrics[3].metric("Customer invoices outstanding", _money(outstanding))

    st.subheader("Project portfolio")
    if projects:
        _project_status_table()
    else:
        st.info("No projects yet. Add one on the **Projects** page.")

    left, right = st.columns(2)
    with left:
        st.subheader("Needs attention")
        alerts = [
            f"{row['project']} · {row['customer']} is marked **{row['health'].lower()}**."
            for row in projects
            if row["health"] != "On track"
        ]
        alerts += [f"{row['item']} from {row['supplier']} is **overdue**." for row in procurement if row["status"] == "Overdue"]
        for message in alerts:
            st.warning(message)
        if not alerts:
            st.success("Nothing needs attention right now.")
    with right:
        st.subheader("Key figures")
        customer_receipts = sum(
            row["amount"] for row in transactions if row["type"] == "Customer receipt" and row["status"] == "Received"
        )
        supplier_commitments = sum(row["value"] for row in procurement)
        st.metric("Customer receipts", _money(customer_receipts))
        st.metric("Supplier commitments", _money(supplier_commitments))
        if projects:
            average = sum(row["progress"] for row in projects) / len(projects)
            st.progress(average / 100, text=f"Average project progress · {average:.0f}%")

    if projects:
        st.subheader("Inquiry pipeline")
        counts = pd.Series([row["stage"] for row in projects]).value_counts()
        order = [stage for stage in _PROJECT_STAGES if stage in counts] + [s for s in counts.index if s not in _PROJECT_STAGES]
        st.dataframe(
            pd.DataFrame({"Current stage": order, "Projects": [int(counts[s]) for s in order]}),
            hide_index=True,
            width="stretch",
        )

    st.subheader("Approvals awaiting action")
    if pending:
        st.dataframe(pd.DataFrame(pending), hide_index=True, width="stretch")
    else:
        st.success("No approvals are waiting.")

    st.subheader("Recent project activity")
    activity = _data().get("activity", [])
    if activity:
        for entry in reversed(activity[-8:]):
            st.write(f"{entry['event']} · {entry['date'].strftime('%d %b %Y')}")
    else:
        st.caption("Activity will appear here as projects, purchases and records are added.")


def _projects() -> None:
    title_col, action_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        st.title("Projects")
    with action_col:
        with st.container(horizontal_alignment="right"):
            st.button(
                "Add new project",
                type="primary",
                icon=":material/add:",
                key="add_project_row",
                on_click=_add_project_row,
            )
    st.write("Track customer orders, project stage, accountable owners, and delivery health.")
    _project_editor_rows()
    st.caption("Click the edit button to change a project. In edit mode, pick from each dropdown or type a new "
               "value, add comments with the comment button, then click save.")


# ---------------------------------------------------------------------------
# Attachments, project selection and form helpers
# ---------------------------------------------------------------------------


def _form_version(name: str) -> int:
    return st.session_state.setdefault("projectflow_form_versions", {}).get(name, 0)


def _reset_form(name: str) -> None:
    """Give a form fresh widgets next run, so it shows the saved values and an empty uploader."""
    versions = st.session_state.setdefault("projectflow_form_versions", {})
    versions[name] = versions.get(name, 0) + 1


def _file_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{max(size / 1024, 0.1):.0f} KB"


def _files_from_upload(uploads) -> list[dict]:
    files = []
    for upload in uploads or []:
        mime = upload.type or "application/octet-stream"
        files.append(
            {
                "id": db.save_attachment(upload.name, mime, upload.size, upload.getvalue()),
                "name": upload.name,
                "type": mime,
                "size": upload.size,
                "uploaded": date.today(),
                "by": st.session_state.get("user", ""),
            }
        )
    return files


def _find_attachment(files: list, file_key: str) -> int:
    return next((i for i, f in enumerate(files) if str(f.get("id") or i) == file_key), -1)


def _remove_attachment(files: list, file_key: str) -> None:
    index = _find_attachment(files, file_key)
    if index >= 0:
        removed = files.pop(index)
        if removed.get("id"):
            db.delete_attachment(removed["id"])
        st.session_state.projectflow_notice = f"Attachment deleted · {removed['name']}"
        _save_changes()


def _rename_attachment(files: list, file_key: str, widget: str) -> None:
    index = _find_attachment(files, file_key)
    new_name = str(st.session_state.get(widget, "")).strip()
    if index < 0 or not new_name:
        return
    file = files[index]
    old_ext, new_ext = Path(file["name"]).suffix, Path(new_name).suffix
    if old_ext and not new_ext:
        new_name += old_ext  # keep the file type so it still opens on the PC
    if new_name != file["name"]:
        st.session_state.projectflow_notice = f"Attachment renamed · {file['name']} → {new_name}"
        file["name"] = new_name
        _save_changes()


def _replace_attachment(files: list, file_key: str, widget: str) -> None:
    index = _find_attachment(files, file_key)
    upload = st.session_state.get(widget)
    if index < 0 or upload is None:
        return
    old = files[index]
    new = _files_from_upload([upload])[0]
    files[index] = new
    if old.get("id"):
        db.delete_attachment(old["id"])
    st.session_state.projectflow_notice = f"Attachment replaced · {old['name']} → {new['name']}"
    _save_changes()


_PREVIEW_TEXT = (".txt", ".csv", ".log", ".json", ".md")


def _previewable(file: dict) -> bool:
    return str(file.get("type", "")).startswith("image/") or file["name"].lower().endswith(_PREVIEW_TEXT)


@st.dialog("Preview", width="large")
def _preview_attachment(name: str, mime: str, raw: bytes) -> None:
    st.caption(name)
    if mime.startswith("image/"):
        st.image(raw, width="stretch")
    elif name.lower().endswith(".csv"):
        try:
            st.dataframe(pd.read_csv(io.BytesIO(raw)), hide_index=True)
        except Exception:
            st.code(raw.decode("utf-8", errors="replace")[:20000])
    else:
        st.code(raw.decode("utf-8", errors="replace")[:20000], language=None)


def _save_uploads(files: list, group: str, widget: str) -> None:
    added = _files_from_upload(st.session_state.get(widget))
    if not added:
        return
    files.extend(added)
    _reset_form(group)
    st.session_state.projectflow_notice = f"{len(added)} file(s) saved · " + ", ".join(f["name"] for f in added)
    _save_changes()
    st.toast(st.session_state.projectflow_notice, icon=":material/check_circle:")


def _files_panel(files: list, key: str) -> None:
    """For edit windows: the saved files (download, rename, replace, delete) and an upload with its own Save."""
    if files:
        _attachment_list(files, key, preview=False)
    else:
        st.caption("No files attached yet.")
    group = f"{key}_upload"
    widget = f"{group}_{_form_version(group)}"
    uploads = st.file_uploader("Add files from PC", accept_multiple_files=True, key=widget,
                               help="Remove a wrong file with ✕ before saving.")
    if uploads:
        st.button(f"Save uploaded files ({len(uploads)})", type="primary", icon=":material/upload:",
                  key=f"{group}_save", on_click=_save_uploads, args=(files, group, widget))


def _attachment_list(files: list, key: str, preview: bool = True) -> None:
    """Each attachment with Download, Preview, Rename, Replace and Delete."""
    if not files:
        return
    engine = db.engine()
    st.markdown(f"**Attachments ({len(files)})**")
    for index, file in enumerate(files):
        file_key = str(file.get("id") or index)
        wkey = f"{key}_{file_key}"
        fetch = (lambda aid=file.get("id"), raw=file.get("data"):
                 raw if raw is not None else db.read_attachment(aid, engine))  # fetched only when needed
        with st.container(border=True, horizontal=True, vertical_alignment="center", gap="small"):
            details = f"{_file_size(file['size'])} · {file['uploaded'].strftime('%d %b %Y')}"
            if file.get("by"):
                details += f" · {file['by']}"
            with st.container(width="stretch"):
                st.markdown(f":material/attach_file: **{file['name']}**  \n:gray[{details}]")
            st.download_button(
                "Download", data=fetch, file_name=file["name"], mime=file["type"],
                icon=":material/download:", on_click="ignore", key=f"{wkey}_download",
            )
            if preview and _previewable(file):
                if st.button("Preview", icon=":material/visibility:", key=f"{wkey}_preview"):
                    _preview_attachment(file["name"], file["type"], fetch())
            with st.popover("More", icon=":material/more_vert:", key=f"{wkey}_more"):
                st.text_input("Rename file", value=file["name"], key=f"{wkey}_name")
                st.button("Save name", icon=":material/edit:", key=f"{wkey}_rename",
                          on_click=_rename_attachment, args=(files, file_key, f"{wkey}_name"))
                st.divider()
                st.file_uploader("Replace with another file from PC", key=f"{wkey}_new")
                st.button("Replace file", icon=":material/swap_horiz:", key=f"{wkey}_replace",
                          on_click=_replace_attachment, args=(files, file_key, f"{wkey}_new"))
            with st.popover("Delete", icon=":material/delete:", key=f"{wkey}_delete"):
                st.write(f"Delete **{file['name']}**? This can't be undone.")
                st.button("Yes, delete", type="primary", icon=":material/delete:", key=f"{wkey}_confirm",
                          on_click=_remove_attachment, args=(files, file_key))


def _project_label(project: dict) -> str:
    return f"{project['project']}  ·  {project['customer']}"


def _select_project(key: str) -> dict | None:
    """Project selector shared by the project workspace pages (remembers the last choice)."""
    projects = _saved_projects()
    if not projects:
        st.info("No saved projects yet. Add and save a project on the **Projects** page first.")
        return None
    by_id = {row["id"]: row for row in projects}
    ids = list(by_id)
    active = st.session_state.get("projectflow_active_project")
    if st.session_state.get(key) not in ids:
        st.session_state.pop(key, None)
    st.selectbox(
        "Project",
        ids,
        index=ids.index(active) if active in ids else 0,
        format_func=lambda pid: _project_label(by_id[pid]),
        key=key,
    )
    st.session_state.projectflow_active_project = st.session_state[key]
    return by_id[st.session_state[key]]


# ---------------------------------------------------------------------------
# Inquiry-to-delivery tracker
# ---------------------------------------------------------------------------

_STATUS_OPTIONS = ["Not started", "In progress", "Done", "Not applicable"]
_STATUS_ICONS = {
    "Not started": ":material/radio_button_unchecked:",
    "In progress": ":material/pending:",
    "Done": ":material/check_circle:",
    "Not applicable": ":material/block:",
}
_CLOSED = {"Done", "Not applicable"}

# (key, title, date label, person label, extra fields). Field: (name, label, kind[, options])
_LIFECYCLE = [
    ("inquiry", "Inquiry received", "Date received", "Received by", [
        ("source", "Received from (customer contact)", "text"),
        ("email", "Contact email", "text"),
        ("channel", "Received via", "select", ["Email", "Phone", "Site visit", "Tender / portal", "Other"]),
        ("reference", "Inquiry reference", "text"),
    ]),
    ("architecture", "System architecture", "Date", "Prepared by", [
        ("summary", "Architecture summary", "textarea"),
    ]),
    ("boq", "BOQ", "Date", "Prepared by", [("boq_total", "BOQ total (PKR)", "money")]),
    ("drawings", "Drawings", "Date", "Prepared by", []),
    ("cost_sheet", "Cost sheet", "Date", "Prepared by", [
        ("total_cost", "Total cost without GST (PKR)", "money"),
        ("total_cost_gst", "Total cost with GST (PKR)", "money"),
    ]),
    ("margin", "Profit margin", "Date", "Approved by", [
        ("margin_pct", "Profit margin (% on cost)", "percent"),
    ]),
    ("submission", "Proposal submission", "Submission date", "Submitted by", [
        ("submitted_to", "Submitted to", "text"),
        ("proposal_ref", "Proposal reference", "text"),
        ("quoted_ex_gst", "Quoted price without GST (PKR)", "money"),
        ("quoted_value", "Quoted price with GST (PKR)", "money"),
    ]),
    ("po", "Purchase order (PO)", "PO date", "Followed up by", [
        ("po_status", "PO status", "select", ["Awaiting", "Received", "On hold", "Lost"]),
        ("po_number", "PO number", "text"),
        ("po_value", "PO value (PKR)", "money"),
    ]),
    ("procurement", "Procurement", "Date", "Responsible", []),
    ("budget", "Budget approval", "Approval date", "Approved by", [
        ("budget_amount", "Approved budget (PKR)", "money"),
    ]),
    ("site_visits", "Site visits", "Date", "Responsible", []),
    ("delivery", "Delivery", "Delivery date", "Delivered by", [
        ("received_by", "Received by (customer)", "text"),
        ("acceptance", "Customer acceptance", "select", ["Pending", "Accepted", "Accepted with remarks", "Rejected"]),
    ]),
]
# From the BOQ onward every stage records who approved it (unless approval is already its main person field).
_APPROVAL_FROM = "boq"
_approval_started = False
for _key, _title, _date_label, _person_label, _fields in _LIFECYCLE:
    _approval_started = _approval_started or _key == _APPROVAL_FROM
    if _approval_started and _person_label != "Approved by":
        _fields.insert(0, ("approved_by", "Approved by", "text"))

_PROJECT_STAGES = [title for _, title, *_ in _LIFECYCLE] + ["Completed"]


def _lifecycle(project_id: int) -> dict:
    return _data()["lifecycle"].setdefault(project_id, {})


def _stage(project_id: int, key: str) -> dict:
    return _lifecycle(project_id).setdefault(key, {})


def _stage_status(project_id: int, key: str) -> str:
    return _lifecycle(project_id).get(key, {}).get("status", "Not started")


def _sync_project_progress(project_id: int) -> None:
    """Project stage = first open lifecycle stage; progress = share of closed stages."""
    row = next((r for r in _data()["projects"] if r["id"] == project_id), None)
    if row is None:
        return
    statuses = [_stage_status(project_id, key) for key, *_ in _LIFECYCLE]
    row["progress"] = round(sum(s in _CLOSED for s in statuses) / len(statuses) * 100)
    row["stage"] = next(
        (title for (key, title, *_), status in zip(_LIFECYCLE, statuses) if status not in _CLOSED),
        "Completed",
    )
    # Let the Projects page rebuild these widgets from the new values.
    for field in ("stage", "progress"):
        st.session_state.pop(_field_key(project_id, field), None)


def _stage_date(project_id: int, key: str) -> str:
    when = _lifecycle(project_id).get(key, {}).get("date")
    return when.strftime("%d %b %Y") if when else ""


_GST_RATE = 18.0  # standard sales tax rate in Pakistan


def _quoted_price(cost: float, margin_pct: float) -> float:
    """Profit is a markup on cost, so it can be above 100%: 120% on 1,000,000 quotes 2,200,000."""
    return cost * (1 + margin_pct / 100)


def _boq_lines(project_id: int) -> list[dict]:
    return [line for line in _data()["boq"] if line["project_id"] == project_id]


def _boq_lines_total(project_id: int) -> float:
    return sum(line["qty"] * line["rate"] for line in _boq_lines(project_id))


def _boq_total(project_id: int) -> float:
    """The BOQ total typed on the tracker's BOQ stage; if none, the sum of the BOQ lines."""
    entered = float(_lifecycle(project_id).get("boq", {}).get("boq_total") or 0)
    return entered or _boq_lines_total(project_id)


def _signed(amount: float) -> str:
    return ("+" if amount >= 0 else "-") + _money(amount)


def _expenses(project_id: int) -> list[dict]:
    return [row for row in _data()["expenses"] if row.get("project_id") == project_id]


def _actual_cost(project_id: int) -> float:
    return sum(float(row.get("amount") or 0) for row in _expenses(project_id))


def _quoted_cost(project_id: int) -> float:
    """The quoted price without GST (GST is paid by the client, so it is not part of our price)."""
    record = _stage(project_id, "submission")
    ex_gst = float(record.get("quoted_ex_gst") or 0)
    if ex_gst:
        return ex_gst
    return float(record.get("quoted_value") or 0) / (1 + _GST_RATE / 100)


def _quoted_with_gst(project_id: int) -> float:
    record = _stage(project_id, "submission")
    with_gst = float(record.get("quoted_value") or 0)
    return with_gst or float(record.get("quoted_ex_gst") or 0) * (1 + _GST_RATE / 100)


def _cost_heads(project_id: int) -> None:
    """Three separate heads: BOQ cost, quoted cost (with profit) and the actual cost spent."""
    boq, quoted, actual = _boq_total(project_id), _quoted_cost(project_id), _actual_cost(project_id)
    cols = st.columns(4, border=True)
    cols[0].metric("BOQ cost", _money(boq),
                   f"{_signed(actual - boq)} spent vs BOQ" if actual and boq else None,
                   delta_color="inverse" if actual and boq else "off")
    cols[1].metric("Quoted price (without GST)", _money(quoted),
                   f"{_signed(quoted - boq)} vs BOQ" if quoted and boq else None, delta_color="off")
    if quoted:
        with_gst = _quoted_with_gst(project_id)
        cols[1].caption(f"With GST: **{_money(with_gst)}** · GST **{_money(with_gst - quoted)}** is paid by the client")
    cols[2].metric("Actual cost spent", _money(actual), f"{len(_expenses(project_id))} expense entries",
                   delta_color="off", delta_arrow="off")
    profit = quoted - actual
    cols[3].metric("Profit (quoted without GST − spent)", (_signed(profit) if quoted else "—"),
                   f"{profit / actual * 100:.1f}% on cost spent" if quoted and actual else None,
                   delta_color="normal" if profit >= 0 else "inverse")


_EXPENSE_CATEGORIES = ["Material / equipment", "Labour", "Subcontractor", "Transport / freight", "Travel & site expenses",
                       "Tools & consumables", "Testing & calibration", "Duties & taxes", "Other"]


def _delete_expense(expense_id: str) -> None:
    rows = _data()["expenses"]
    row = next((r for r in rows if r["id"] == expense_id), None)
    if row is None:
        return
    rows.remove(row)
    for file in row.get("attachments", []):
        if file.get("id"):
            db.delete_attachment(file["id"])
    st.session_state.projectflow_notice = f"Expense deleted · {row.get('item') or row['description']} · {_money(row['amount'])}"
    _save_changes()


@st.dialog("Edit expense", width="large")
def _edit_expense(expense_id: str) -> None:
    row = next(r for r in _data()["expenses"] if r["id"] == expense_id)
    categories = _with_current(_merged_options(_EXPENSE_CATEGORIES, {r["category"] for r in _data()["expenses"]}),
                               row["category"])
    with st.form("edit_expense"):
        cols = st.columns(3)
        when = cols[0].date_input("Date", value=row.get("date"), format="DD/MM/YYYY")
        category = cols[1].selectbox("Head / category", categories, index=_index_of(categories, row["category"]),
                                     accept_new_options=True)
        amount = cols[2].number_input("Amount spent (PKR)", min_value=0.0, step=1000.0, value=float(row["amount"]),
                                      format="%.0f")
        cols = st.columns(2)
        item = cols[0].text_input("Item / material name", value=row.get("item", ""))
        paid_to = cols[1].text_input("Paid to (supplier / person)", value=row.get("paid_to", ""))
        description = st.text_input("Description", value=row["description"])
        notes = st.text_area("Notes", value=row.get("notes", ""), height=80)
        saved = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
    st.markdown("**Receipts / bills**")
    _files_panel(row.setdefault("attachments", []), f"expense_dialog_{row['id']}")
    if saved:
        if not (item.strip() or description.strip()) or amount <= 0:
            st.error("Enter the item / material name (or a description) and an amount above zero.")
        else:
            row.update(date=when, category=(category or "Other").strip(), amount=amount, item=item.strip(),
                       description=description.strip(), paid_to=paid_to.strip(), notes=notes.strip())
            _notify(f"Expense updated · {row.get('item') or row['description']}")


def _costs() -> None:
    st.title("Project costs")
    st.write("Three separate heads for each project: the **BOQ cost**, the **quoted cost** (with profit) "
             "and the **actual cost spent** on the project.")
    project = _select_project("costs_project")
    if project is None:
        return
    pid = project["id"]
    _cost_heads(pid)
    margin = float(_stage(pid, "margin").get("margin_pct") or 0)
    budget = float(_stage(pid, "budget").get("budget_amount") or 0)
    notes = ["BOQ cost comes from the **BOQ** stage (or the BOQ lines)",
             "quoted cost from **Proposal submission → Quoted value**"]
    if margin:
        notes.append(f"profit margin set at **{margin:g}%**")
    if budget:
        notes.append(f"approved budget **{_money(budget)}** · spent so far **{_actual_cost(pid) / budget * 100:.0f}%**")
    st.caption(" · ".join(notes) + ".")

    st.subheader("Actual cost spent")
    rows = _expenses(pid)
    if not rows:
        st.info("No expenses recorded for this project yet. Add what is spent below.")
    else:
        by_head: dict[str, list] = {}
        for row in rows:
            by_head.setdefault(row["category"], []).append(row)
        widths = [1.1, 2.2, 2.4, 1.8, 1.4, 0.6, 0.5, 0.5]
        for head, head_rows in by_head.items():
            subtotal = sum(float(r["amount"]) for r in head_rows)
            with st.container(border=True):
                st.markdown(f"**{head}** · {len(head_rows)} item(s) · subtotal **{_money(subtotal)}**")
                header = st.columns(widths, vertical_alignment="bottom")
                for col, label in zip(header, ["Date", "Item / material", "Description", "Paid to", "Amount", "Files"]):
                    col.caption(label)
                for row in head_rows:
                    cols = st.columns(widths, vertical_alignment="center")
                    cols[0].write(row["date"].strftime("%d %b %Y") if row.get("date") else "—")
                    cols[1].write(f"**{row['item']}**" if row.get("item") else "—")
                    cols[2].write(row["description"] + (f"  \n:gray[{row['notes']}]" if row.get("notes") else ""))
                    cols[3].write(row.get("paid_to") or "—")
                    cols[4].write(f"**{_money(row['amount'])}**")
                    cols[5].write(str(len(row.get("attachments", []))) if row.get("attachments") else "—")
                    if cols[6].button("", icon=":material/edit:", help="Edit this expense", type="tertiary",
                                      key=f"expense_edit_{row['id']}"):
                        _edit_expense(row["id"])
                    with cols[7].popover("", icon=":material/delete:", help="Delete this expense", type="tertiary",
                                         key=f"expense_delete_{row['id']}"):
                        st.write(f"Delete **{row.get('item') or row['description']}** ({_money(row['amount'])})?")
                        st.button("Yes, delete", type="primary", icon=":material/delete:",
                                  key=f"expense_confirm_{row['id']}", on_click=_delete_expense, args=(row["id"],))
        with_files = [row for row in rows if row.get("attachments")]
        if with_files:
            with st.expander(f"Receipts & bills ({sum(len(r['attachments']) for r in with_files)})",
                             icon=":material/receipt_long:"):
                for row in with_files:
                    st.markdown(f"**{row.get('item') or row['description']}** · {_money(row['amount'])}")
                    _attachment_list(row["attachments"], f"expense_{row['id']}")

    form = f"expense_{pid}"
    adding = st.session_state.setdefault("projectflow_adding_expense", set())
    if pid not in adding:
        st.button("Add an expense", icon=":material/add:", type="primary", key=f"{form}_open",
                  on_click=adding.add, args=(pid,))
        return
    version = _form_version(form)
    k = lambda name: f"{form}_{name}_{version}"
    with st.form(f"{form}_form_{version}"):
        st.markdown("**New expense**")
        cols = st.columns(3)
        when = cols[0].date_input("Date", value=date.today(), format="DD/MM/YYYY", key=k("date"))
        category = cols[1].selectbox(
            "Head / category", _merged_options(_EXPENSE_CATEGORIES, {r["category"] for r in _data()["expenses"]}),
            index=None, placeholder="Select or type a head", accept_new_options=True, key=k("category"))
        amount = cols[2].number_input("Amount spent (PKR)", min_value=0.0, step=1000.0, format="%.0f", key=k("amount"))
        cols = st.columns(2)
        item = cols[0].text_input("Item / material name", placeholder="e.g. Basler camera, 16 mm lens, cable tray",
                                  key=k("item")).strip()
        paid_to = cols[1].text_input("Paid to (supplier / person)", key=k("paid_to")).strip()
        description = st.text_input("Description", key=k("description")).strip()
        notes = st.text_area("Notes", height=80, key=k("notes")).strip()
        uploads = st.file_uploader("Attach receipts / bills from PC", accept_multiple_files=True, key=k("files"))
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save expense", type="primary", icon=":material/save:")
            closed = st.form_submit_button("Close", icon=":material/close:")
    if closed:
        adding.discard(pid)
        _reset_form(form)
        st.rerun()
    if submitted:
        if not (item or description) or amount <= 0:
            st.error("Enter the item / material name (or a description) and an amount above zero.")
            return
        _data()["expenses"].append({
            "id": uuid.uuid4().hex, "project_id": pid, "date": when, "category": (category or "Other").strip(),
            "item": item, "description": description, "paid_to": paid_to, "amount": amount, "notes": notes,
            "attachments": _files_from_upload(uploads),
        })
        adding.discard(pid)
        _reset_form(form)
        _notify(f"{project['project']} · expense added · {item or description} · {_money(amount)}")


def _design_items(project_id: int) -> list[dict]:
    return [item for item in _data()["design_items"] if item["project_id"] == project_id]


def _stage_summary(project: dict, key: str) -> None:
    """Read-only figures pulled from the other pages for a stage."""
    pid = project["id"]
    if key == "boq":
        lines = _boq_lines(pid)
        st.caption(f"BOQ lines: **{len(lines)}** · total of lines: **{_money(_boq_lines_total(pid))}** · "
                   "add or change lines on the **BOQ** page. Type the **BOQ total (PKR)** below to use your own "
                   "figure (for example from your Excel BOQ); it is compared with the cost and quoted value.")
    elif key == "drawings":
        items = _design_items(pid)
        files = sum(len(item["attachments"]) for item in items)
        st.caption(f"Design items: **{len(items)}** · drawings attached to them: **{files}** · "
                   "manage them on **Design & reviews**.")
    elif key == "cost_sheet":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        hint = f" · without-GST cost + {_GST_RATE:g}% GST = **{_money(cost * (1 + _GST_RATE / 100))}**" if cost else ""
        st.caption(f"For reference, BOQ total: **{_money(_boq_total(pid))}**{hint}. "
                   "Profit margin and the suggested quote use the cost without GST.")
    elif key == "margin":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        margin = _stage(pid, "margin").get("margin_pct", 0.0)
        st.caption(f"Cost without GST: **{_money(cost)}** · with **{margin:g}%** profit on cost the quoted price is "
                   f"**{_money(_quoted_price(cost, margin))}**")
    elif key == "submission":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        margin = _stage(pid, "margin").get("margin_pct", 0.0)
        if cost:
            suggested = _quoted_price(cost, margin)
            st.caption(f"Suggested quote from the cost sheet and margin: **{_money(suggested)}** without GST · "
                       f"**{_money(suggested * (1 + _GST_RATE / 100))}** with {_GST_RATE:g}% GST")
        st.caption("Enter the price without GST (our price). If you only enter the price with GST, "
                   f"the price without GST is worked out at {_GST_RATE:g}%.")
    elif key == "procurement":
        rows = [row for row in _data()["procurement"] if row.get("project") == project["project"]]
        st.caption(f"Purchase requests / orders for this project: **{len(rows)}** · value "
                   f"**{_money(sum(row['value'] for row in rows))}** · manage them on **Procurement**.")


def _field_widget(spec: tuple, current, key: str, project_id: int):
    name, label, kind = spec[:3]
    if kind == "text":
        return st.text_input(label, value=current or "", key=key).strip()
    if kind == "textarea":
        return st.text_area(label, value=current or "", height=90, key=key).strip()
    if kind == "money":
        return st.number_input(label, min_value=0.0, step=10000.0, value=float(current or 0), format="%.0f", key=key)
    if kind == "percent":
        return st.number_input(label, min_value=0.0, step=1.0, value=float(current or 0), key=key)
    options = spec[3]
    return st.selectbox(label, options, index=options.index(current) if current in options else 0, key=key)


def _stage_editing() -> set:
    return st.session_state.setdefault("projectflow_stage_editing", set())


def _stage_value_text(spec: tuple, value) -> str:
    kind = spec[2]
    if kind == "money":
        return _money(value)
    if kind == "percent":
        return f"{value:g}%"
    return str(value)


def _stage_details(record: dict, date_label: str, person_label: str, fields: list) -> None:
    """Saved values of a stage, read-only."""
    items = [("Status", record.get("status", "Not started"))]
    if record.get("date"):
        items.append((date_label, record["date"].strftime("%d %b %Y")))
    if record.get("person"):
        items.append((person_label, record["person"]))
    for spec in fields:
        value = record.get(spec[0])
        if value not in (None, "", 0, 0.0):
            items.append((spec[1], _stage_value_text(spec, value)))
    cols = st.columns(3)
    for index, (label, value) in enumerate(items):
        with cols[index % 3]:
            st.caption(label)
            st.write(value)
    if record.get("notes"):
        st.caption("Notes")
        st.write(record["notes"])
    if len(items) == 1 and not record.get("notes"):
        st.caption("Nothing recorded for this stage yet.")


def _stage_form(project: dict, key: str, title: str, date_label: str, person_label: str, fields: list) -> None:
    pid = project["id"]
    record = _stage(pid, key)
    form = f"lifecycle_{pid}_{key}"
    version = _form_version(form)
    k = lambda name: f"{form}_{name}_{version}"
    with st.form(f"{form}_form_{version}"):
        st.markdown(f"**Edit stage · {title}**")
        cols = st.columns(3)
        with cols[0]:
            status = st.selectbox(
                "Status", _STATUS_OPTIONS,
                index=_STATUS_OPTIONS.index(record.get("status", "Not started")), key=k("status"),
            )
        with cols[1]:
            when = st.date_input(date_label, value=record.get("date"), format="DD/MM/YYYY", key=k("date"))
        with cols[2]:
            person = st.text_input(person_label, value=record.get("person", ""), key=k("person")).strip()
        values = {spec[0]: _field_widget(spec, record.get(spec[0]), k(spec[0]), pid) for spec in fields}
        notes = st.text_area("Notes", value=record.get("notes", ""), height=80, key=k("notes")).strip()
        uploads = st.file_uploader("Attach files from PC", accept_multiple_files=True, key=k("files"))
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save stage", type="primary", icon=":material/save:")
            cancelled = st.form_submit_button("Cancel", icon=":material/close:")
    if cancelled:
        _stage_editing().discard((pid, key))
        _reset_form(form)
        st.rerun()
    if submitted:
        record.update(status=status, date=when, person=person, notes=notes, **values)
        record.setdefault("attachments", []).extend(_files_from_upload(uploads))
        _reset_form(form)
        _stage_editing().discard((pid, key))
        _sync_project_progress(pid)
        _notify(f"{project['project']} · {title} · {status.lower()}")


def _delete_site_visit(visits: list, visit_id: str) -> None:
    index = next((i for i, v in enumerate(visits) if v.get("id") == visit_id), -1)
    if index < 0:
        return
    removed = visits.pop(index)
    for file in removed.get("attachments", []):
        if file.get("id"):
            db.delete_attachment(file["id"])
    st.session_state.projectflow_notice = f"Site visit deleted · {removed.get('purpose', '')}"
    _save_changes()


def _visit_editing() -> set:
    return st.session_state.setdefault("projectflow_visit_editing", set())


def _site_visit_card(project: dict, visits: list, visit: dict, number: int) -> None:
    """One site visit: a short summary with Edit and Delete; Edit opens the form with Save changes."""
    vid = visit.setdefault("id", uuid.uuid4().hex)
    form = f"visit_{vid}"
    editing = _visit_editing()
    when_text = visit["date"].strftime("%d %b %Y") if visit.get("date") else "No date"
    files = visit.setdefault("attachments", [])
    with st.container(border=True):
        if vid not in editing:
            with st.container(horizontal=True, vertical_alignment="center"):
                with st.container(width="stretch"):
                    st.markdown(f"**Visit {number} · {when_text}** · {visit.get('by', '')}  \n{visit.get('purpose', '')}"
                                + (f"  \n:gray[{visit['notes']}]" if visit.get("notes") else ""))
                st.button("Edit", icon=":material/edit:", key=f"{form}_edit", on_click=editing.add, args=(vid,))
                with st.popover("Delete", icon=":material/delete:", key=f"{form}_delete"):
                    st.write(f"Delete **visit {number}** and its attachments? This can't be undone.")
                    st.button("Yes, delete", type="primary", icon=":material/delete:", key=f"{form}_confirm",
                              on_click=_delete_site_visit, args=(visits, vid))
            if files:
                engine = db.engine()
                with st.container(horizontal=True, gap="small"):
                    for file in files:
                        st.download_button(
                            file["name"], data=(lambda aid=file.get("id"): db.read_attachment(aid, engine)),
                            file_name=file["name"], mime=file["type"], icon=":material/attach_file:",
                            type="tertiary", on_click="ignore", key=f"{form}_dl_{file.get('id')}",
                        )
            return
        version = _form_version(form)
        k = lambda name: f"{form}_{name}_{version}"
        st.markdown(f"**Edit visit {number}**")
        with st.form(f"{form}_form_{version}", border=False):
            cols = st.columns(2)
            when = cols[0].date_input("Visit date", value=visit.get("date"), format="DD/MM/YYYY", key=k("date"))
            by = cols[1].text_input("Visited by", value=visit.get("by", ""), key=k("by")).strip()
            purpose = st.text_input("Purpose", value=visit.get("purpose", ""), key=k("purpose")).strip()
            notes = st.text_area("Observations / notes", value=visit.get("notes", ""), height=80,
                                 key=k("notes")).strip()
            uploads = st.file_uploader("Attach more files from PC", accept_multiple_files=True, key=k("files"))
            with st.container(horizontal=True):
                saved = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
                cancelled = st.form_submit_button("Cancel", icon=":material/close:")
        _attachment_list(files, f"visit_{vid}")
    if cancelled:
        editing.discard(vid)
        _reset_form(form)
        st.rerun()
    if saved:
        if not by or not purpose:
            st.error("Enter who visited and the purpose of the visit.")
            return
        visit.update(date=when, by=by, purpose=purpose, notes=notes)
        files.extend(_files_from_upload(uploads))
        editing.discard(vid)
        _reset_form(form)
        _notify(f"{project['project']} · site visit {number} saved")


def _set_site_visits_status(project_id: int, status: str) -> None:
    record = _stage(project_id, "site_visits")
    record["status"] = status
    if status == "Done" and not record.get("date"):
        record["date"] = date.today()
    _sync_project_progress(project_id)
    st.session_state.projectflow_notice = f"Site visits · {status.lower()}"
    _save_changes()


def _site_visits_status(project: dict, record: dict) -> None:
    pid = project["id"]
    status = record.get("status", "Not started")
    if status == "Done":
        st.caption("All site visits are done.")
        st.button("Reopen site visits", icon=":material/undo:", key=f"visits_reopen_{pid}",
                  on_click=_set_site_visits_status, args=(pid, "In progress" if record.get("visits") else "Not started"))
    elif record.get("visits"):
        st.button("Mark site visits done", icon=":material/task_alt:", key=f"visits_done_{pid}",
                  on_click=_set_site_visits_status, args=(pid, "Done"))


def _visits_started(project_id: int) -> None:
    """Once a site visit is recorded, the Site visits stage is at least In progress."""
    record = _lifecycle(project_id).get("site_visits")
    if record and record.get("visits") and record.get("status", "Not started") == "Not started":
        record["status"] = "In progress"
        _sync_project_progress(project_id)


def _site_visits(project: dict) -> None:
    pid = project["id"]
    visits = _stage(pid, "site_visits").setdefault("visits", [])
    st.markdown(f"**Visits ({len(visits)})**")
    if not visits:
        st.caption("No site visits yet.")
    for index, visit in enumerate(visits, start=1):
        _site_visit_card(project, visits, visit, index)
    form = f"site_visit_{pid}"
    adding = st.session_state.setdefault("projectflow_adding_visit", set())
    if pid not in adding:
        st.button("Add site visit", icon=":material/add:", key=f"{form}_open",
                  on_click=adding.add, args=(pid,))
        return
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**New site visit**")
        cols = st.columns(2)
        when = cols[0].date_input("Visit date", value=date.today(), format="DD/MM/YYYY", key=f"{form}_date_{version}")
        by = cols[1].text_input("Visited by", key=f"{form}_by_{version}").strip()
        purpose = st.text_input("Purpose", key=f"{form}_purpose_{version}").strip()
        notes = st.text_area("Observations / notes", height=80, key=f"{form}_notes_{version}").strip()
        uploads = st.file_uploader("Attach files from PC (photos, reports)", accept_multiple_files=True,
                                   key=f"{form}_files_{version}")
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save visit", type="primary", icon=":material/save:")
            cancelled = st.form_submit_button("Cancel", icon=":material/close:")
    if cancelled:
        adding.discard(pid)
        _reset_form(form)
        st.rerun()
    if submitted:
        if not by or not purpose:
            st.error("Enter who visited and the purpose of the visit.")
            return
        visits.append({"id": uuid.uuid4().hex, "date": when, "by": by, "purpose": purpose, "notes": notes,
                       "attachments": _files_from_upload(uploads)})
        adding.discard(pid)
        _visits_started(pid)
        _reset_form(form)
        _notify(f"{project['project']} · site visit added · {purpose}")


def _open_stages() -> dict:
    """Which stage sections the user opened or closed, so they stay that way between pages."""
    return st.session_state.setdefault("projectflow_open_stages", {})


def _remember_stage_panel(panel: str) -> None:
    _open_stages()[panel] = bool(st.session_state.get(panel))


def _tracker() -> None:
    st.title("Inquiry tracker")
    st.write("Follow each inquiry from the first contact to delivery. Save each stage as it moves forward.")
    project = _select_project("tracker_project")
    if project is None:
        return
    pid = project["id"]
    _visits_started(pid)  # visits saved before this rule existed

    statuses = {key: _stage_status(pid, key) for key, *_ in _LIFECYCLE}
    closed = sum(status in _CLOSED for status in statuses.values())
    current = next((title for key, title, *_ in _LIFECYCLE if statuses[key] not in _CLOSED), "Completed")
    cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
    po = _stage(pid, "po")
    metrics = st.columns(2)
    metrics[0].metric("Current stage", current)
    metrics[1].metric("PO", po.get("po_status", "Awaiting"),
                      _money(po["po_value"]) if po.get("po_value") else None, delta_color="off")
    _cost_heads(pid)
    st.caption("Add what is spent on the **Project costs** page.")
    st.progress(closed / len(_LIFECYCLE), text=f"{closed} of {len(_LIFECYCLE)} stages closed")

    with st.expander("Summary", icon=":material/table_chart:"):
        _tracker_summary_table(pid, statuses)

    st.subheader("Stages")
    editing = _stage_editing()
    for number, (key, title, date_label, person_label, fields) in enumerate(_LIFECYCLE, start=1):
        status = statuses[key]
        panel = f"stage_panel_{pid}_{key}"
        with st.expander(f"{number}. {title}  —  {status}", icon=_STATUS_ICONS[status],
                         expanded=_open_stages().get(panel, title == current), key=panel,
                         on_change=_remember_stage_panel, args=(panel,)):
            _stage_summary(project, key)
            record = _lifecycle(pid).get(key, {})
            if key == "site_visits":  # no stage form here: the visits drive this stage
                _site_visits(project)
                _site_visits_status(project, record)
                _attachment_list(record.get("attachments", []), f"stage_{pid}_{key}")
                continue
            _attachment_list(record.get("attachments", []), f"stage_{pid}_{key}")
            if (pid, key) in editing:
                _stage_form(project, key, title, date_label, person_label, fields)
            else:
                _stage_details(record, date_label, person_label, fields)
                st.button("Edit stage", icon=":material/edit:", key=f"stage_edit_{pid}_{key}",
                          on_click=editing.add, args=((pid, key),))


def _tracker_summary_table(pid: int, statuses: dict) -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "#": number,
                    "Stage": title,
                    "Status": statuses[key],
                    "Date": _stage_date(pid, key),
                    "By": _lifecycle(pid).get(key, {}).get("person", ""),
                    "Files": len(_lifecycle(pid).get(key, {}).get("attachments", [])),
                }
                for number, (key, title, *_) in enumerate(_LIFECYCLE, start=1)
            ]
        ),
        hide_index=True,
        width="stretch",
    )


# ---------------------------------------------------------------------------
# Design items
# ---------------------------------------------------------------------------

_DISCIPLINES = [
    "Mechanical structure", "Electrical", "Control & automation", "Instrumentation", "Software", "Civil", "Other",
]
_DESIGN_STATUS = ["Under review", "Approved", "Needs changes", "Released for build"]


def _delete_design_item(item_id: int) -> None:
    items = _data()["design_items"]
    item = next((i for i in items if i["id"] == item_id), None)
    if item:
        items.remove(item)
        for line in _data()["boq"]:
            if line.get("design_item_id") == item_id:
                line["design_item_id"] = None
        st.session_state.projectflow_notice = f"Design item deleted · {item['name']}"


def _design() -> None:
    st.title("Design & reviews")
    st.write("Each project can have several design items: mechanical structures, electrical panels, "
             "control systems and more. Attach drawings to each one; their parts go into the BOQ.")
    project = _select_project("design_project")
    if project is None:
        return
    pid = project["id"]
    disciplines = _merged_options(_DISCIPLINES, {item["discipline"] for item in _data()["design_items"]})

    form = f"design_item_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.subheader("Add a design item")
        cols = st.columns(2)
        discipline = cols[0].selectbox("Type", disciplines, index=None, placeholder="Select or type a type",
                                       accept_new_options=True, key=f"{form}_type_{version}")
        name = cols[1].text_input("Design item", placeholder="e.g. Trolley frame, MCC panel",
                                  key=f"{form}_name_{version}").strip()
        description = st.text_area("Description / design change", height=80, key=f"{form}_desc_{version}").strip()
        cols = st.columns(3)
        revision = cols[0].text_input("Drawing no. / revision", key=f"{form}_rev_{version}").strip()
        lead = cols[1].text_input("Lead", key=f"{form}_lead_{version}").strip()
        status = cols[2].selectbox("Review status", _DESIGN_STATUS, key=f"{form}_status_{version}")
        uploads = st.file_uploader("Attach drawings / files from PC", accept_multiple_files=True,
                                   key=f"{form}_files_{version}")
        submitted = st.form_submit_button("Add design item", type="primary")
    if submitted:
        if not discipline or not name or not lead:
            st.error("Enter the type, the design item and its lead.")
        else:
            _data()["design_items"].append(
                {
                    "id": max((i["id"] for i in _data()["design_items"]), default=0) + 1,
                    "project_id": pid,
                    "discipline": discipline.strip(),
                    "name": name,
                    "description": description,
                    "revision": revision,
                    "lead": lead,
                    "status": status,
                    "attachments": _files_from_upload(uploads),
                }
            )
            _reset_form(form)
            _notify(f"{project['project']} · design item added · {name}")

    items = _design_items(pid)
    st.subheader("Design items")
    if not items:
        st.info("No design items for this project yet.")
        return
    for item in items:
        lines = [line for line in _data()["boq"] if line.get("design_item_id") == item["id"]]
        with st.container(border=True):
            head, edit_col, delete_col = st.columns([12, 1, 1], vertical_alignment="center")
            head.markdown(f"**{item['name']}** · {item['discipline']} · :blue-badge[{item['status']}]")
            if edit_col.button("", icon=":material/edit:", help="Edit this design item", type="tertiary",
                               key=f"design_edit_{item['id']}"):
                _edit_design_item(item["id"])
            delete_col.button("", icon=":material/delete:", help="Delete this design item", type="tertiary",
                              key=f"design_delete_{item['id']}", on_click=_delete_design_item, args=(item["id"],))
            details = [f"Lead: **{item['lead']}**"]
            if item["revision"]:
                details.append(f"Drawing / rev: **{item['revision']}**")
            details.append(f"BOQ lines: **{len(lines)}** ({_money(sum(l['qty'] * l['rate'] for l in lines))})")
            st.caption(" · ".join(details))
            if item["description"]:
                st.write(item["description"])
            _attachment_list(item["attachments"], f"design_{item['id']}")


# ---------------------------------------------------------------------------
# BOQ
# ---------------------------------------------------------------------------

_UNITS = ["Nos", "Set", "Lot", "m", "kg", "Ltr", "Job", "Day"]


def _delete_boq_line(line_id: int) -> None:
    lines = _data()["boq"]
    line = next((l for l in lines if l["id"] == line_id), None)
    if line:
        lines.remove(line)
        st.session_state.projectflow_notice = f"BOQ line removed · {line['description']}"


def _boq() -> None:
    st.title("BOQ")
    st.write("Bill of quantities: the parts and services selected for each design item.")
    project = _select_project("boq_project")
    if project is None:
        return
    pid = project["id"]
    items = {item["id"]: item for item in _design_items(pid)}
    lines = _boq_lines(pid)
    approver = _lifecycle(pid).get("boq", {}).get("approved_by", "")

    metrics = st.columns(3)
    metrics[0].metric("BOQ lines", str(len(lines)))
    entered = float(_lifecycle(pid).get("boq", {}).get("boq_total") or 0)
    metrics[1].metric("BOQ total", _money(_boq_total(pid)),
                      f"lines add up to {_money(_boq_lines_total(pid))}" if entered else None, delta_color="off")
    metrics[2].metric("BOQ approved by", approver or "Not yet")
    if not approver:
        st.caption("Record who approved the BOQ in the **Inquiry tracker** (stage 3, BOQ → Approved by).")

    if lines:
        for line in lines:
            cols = st.columns([3, 2.2, 1, 0.8, 1.3, 1.4, 0.5, 0.5], vertical_alignment="center")
            item = items.get(line.get("design_item_id"))
            cols[0].markdown(f"**{line['description']}**" + (f"  \n{line['make']}" if line["make"] else ""))
            cols[1].caption(f"{line['category']}" + (f" · {item['name']}" if item else ""))
            cols[2].write(f"{line['qty']:g}")
            cols[3].write(line["unit"])
            cols[4].write(_money(line["rate"]))
            cols[5].write(f"**{_money(line['qty'] * line['rate'])}**")
            if cols[6].button("", icon=":material/edit:", help="Edit this line", type="tertiary",
                              key=f"boq_edit_{line['id']}"):
                _edit_boq_line(line["id"])
            cols[7].button("", icon=":material/delete:", help="Remove this line", type="tertiary",
                           key=f"boq_delete_{line['id']}", on_click=_delete_boq_line, args=(line["id"],))
    else:
        st.info("No BOQ lines for this project yet.")

    form = f"boq_line_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.subheader("Add a BOQ line")
        cols = st.columns(2)
        design_id = cols[0].selectbox("Design item", list(items), index=None,
                                      format_func=lambda i: f"{items[i]['name']} · {items[i]['discipline']}",
                                      placeholder="Link to a design item (optional)", key=f"{form}_item_{version}")
        category = cols[1].selectbox("Category", _merged_options(_DISCIPLINES, {l["category"] for l in _data()["boq"]}),
                                     index=None, placeholder="Select or type a category", accept_new_options=True,
                                     key=f"{form}_cat_{version}")
        cols = st.columns(2)
        description = cols[0].text_input("Item description", key=f"{form}_desc_{version}").strip()
        make = cols[1].text_input("Make / model (optional)", key=f"{form}_make_{version}").strip()
        cols = st.columns(3)
        qty = cols[0].number_input("Quantity", min_value=0.0, value=1.0, step=1.0, key=f"{form}_qty_{version}")
        unit = cols[1].selectbox("Unit", _UNITS, accept_new_options=True, key=f"{form}_unit_{version}")
        rate = cols[2].number_input("Unit rate (PKR)", min_value=0.0, step=100.0, key=f"{form}_rate_{version}")
        submitted = st.form_submit_button("Add line", type="primary")
    if submitted:
        if not description or qty <= 0:
            st.error("Enter the item description and a quantity above zero.")
        else:
            if not category and design_id:
                category = items[design_id]["discipline"]
            _data()["boq"].append(
                {
                    "id": max((l["id"] for l in _data()["boq"]), default=0) + 1,
                    "project_id": pid,
                    "design_item_id": design_id,
                    "category": (category or "Other").strip(),
                    "description": description,
                    "make": make,
                    "qty": qty,
                    "unit": unit or "Nos",
                    "rate": rate,
                }
            )
            _reset_form(form)
            _notify(f"{project['project']} · BOQ line added · {description}")

    st.subheader("BOQ files")
    record = _stage(pid, "boq")
    _attachment_list(record.setdefault("attachments", []), f"stage_{pid}_boq")
    form = f"boq_files_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        uploads = st.file_uploader("Attach BOQ files from PC (Excel, PDF…)", accept_multiple_files=True,
                                   key=f"{form}_files_{version}")
        submitted = st.form_submit_button("Upload")
    if submitted and uploads:
        record["attachments"].extend(_files_from_upload(uploads))
        _reset_form(form)
        _notify(f"{project['project']} · BOQ files uploaded ({len(uploads)})")


def _procurement() -> None:
    st.title("Procurement")
    st.write("Purchase requests, supplier orders, receipt checks, and invoice matching.")
    _procurement_table()

    options = _data()["procurement"]
    if options:
        labels = [f"{row['po'] or 'No PO'} · {row['item']}" for row in options]
        with st.form("receipt_check_form"):
            st.subheader("Update purchase / receipt status")
            selected = st.selectbox("Purchase order", range(len(labels)), format_func=lambda i: labels[i])
            receipt_status = st.selectbox(
                "Status",
                [
                    "Request pending approval", "PO approved", "In transit", "Awaiting delivery",
                    "Received — inspection pending", "Received and inspected", "Overdue",
                ],
            )
            cols = st.columns(3)
            approved_by = cols[0].text_input("Approved by (budget approval)", placeholder="e.g. CEO name").strip()
            approved_on = cols[1].date_input("Approval date", value=None, format="DD/MM/YYYY")
            receiver = cols[2].text_input("Received / updated by")
            submitted = st.form_submit_button("Save status", type="primary", icon=":material/save:")
        if submitted:
            row = options[selected]
            approver = approved_by or row.get("approved_by", "")
            if receipt_status.startswith("Received") and not receiver.strip():
                st.error("Enter who received the goods. The receipt is marked incomplete until a receiver is recorded.")
            elif _approval_missing(receipt_status, approver):
                st.error(_APPROVAL_ERROR)
            else:
                row["status"] = receipt_status
                if approved_by:
                    row["approved_by"] = approved_by
                    row["approved_on"] = approved_on or row.get("approved_on") or date.today()
                if receiver.strip():
                    row["receiver"] = receiver.strip()
                _notify(f"Purchase status updated · {row['item']} · {receipt_status}")

    st.info("Before payment: verify the approved PO, received quantity and condition, and matching supplier invoice.")

    with st.form("purchase_request_form", clear_on_submit=True):
        st.subheader("Add a purchase request / order")
        project = _project_picker("Project", "purchase_project")
        item = st.text_input("Item / service")
        supplier = st.text_input("Supplier (if known)")
        po = st.text_input("PO / request number (if any)")
        due = st.date_input("Expected delivery", value=None, format="DD/MM/YYYY")
        value = st.number_input("Estimated value (PKR)", min_value=0.0, step=1000.0, format="%.0f")
        cols = st.columns(2)
        approved_by = cols[0].text_input("Approved by (budget approval)", placeholder="Leave empty if not approved yet")
        approved_on = cols[1].date_input("Approval date", value=None, format="DD/MM/YYYY")
        uploads = st.file_uploader("Attach files from PC (quotation, PO, invoice…)", accept_multiple_files=True)
        submitted = st.form_submit_button("Save request", type="primary", icon=":material/save:")
    if submitted:
        if not item.strip():
            st.error("Enter an item or service for the request.")
        else:
            options.append(
                {
                    "project": project,
                    "item": item.strip(),
                    "supplier": supplier.strip() or "Supplier to be confirmed",
                    "po": po.strip(),
                    "due": due.strftime("%d %b %Y") if due else "To be confirmed",
                    "value": value,
                    "status": "PO approved" if approved_by.strip() else "Request pending approval",
                    "approved_by": approved_by.strip(),
                    "approved_on": (approved_on or date.today()) if approved_by.strip() else None,
                    "attachments": _files_from_upload(uploads),
                }
            )
            _notify(f"Purchase request added · {item.strip()}")


def _inspection() -> None:
    st.title("Inspection & delivery")
    st.write("Record site readiness, inspection locations, evidence, and results.")
    findings = _data()["findings"]
    left, right = st.columns(2)
    with left:
        st.subheader("Site work release")
        permit_ok = st.checkbox(
            "Required site permit approved by authorized personnel",
            key="projectflow_permit",
        )
        safety_ok = st.checkbox(
            "Project safety plan reviewed and approved",
            key="projectflow_safety_plan",
        )
        team_ok = st.checkbox(
            "Qualified team and calibrated equipment confirmed",
            key="projectflow_team_ready",
        )
    with right:
        st.subheader("Inspection summary")
        cols = st.columns(3)
        cols[0].metric("Locations recorded", str(len(findings)))
        cols[1].metric("Passed", str(sum(row["result"] == "Pass" for row in findings)))
        cols[2].metric("Need review", str(sum(row["result"] == "Finding requires review" for row in findings)))

    if permit_ok and safety_ok and team_ok:
        st.success("Readiness checks are marked complete. Verify actual site authorization before real work.")
        with st.form("inspection_finding_form", clear_on_submit=True):
            st.subheader("Record an inspection location")
            project = _project_picker("Project", "inspection_project")
            location = st.text_input("Location / equipment ID")
            inspector = st.text_input("Inspected by")
            result = st.selectbox("Result", ["Pass", "Finding requires review", "Not accessible"])
            evidence = st.text_input("Evidence reference (image / file name)")
            notes = st.text_input("Notes")
            submitted = st.form_submit_button("Save inspection record", type="primary")
        if submitted:
            missing = [
                name
                for name, value in (
                    ("location ID", location),
                    ("inspector", inspector),
                    ("evidence reference", evidence),
                )
                if not value.strip()
            ]
            if missing:
                st.error("Complete the required fields: " + ", ".join(missing) + ".")
            else:
                findings.append(
                    {
                        "project": project or "—",
                        "location": location.strip(),
                        "inspector": inspector.strip(),
                        "result": result,
                        "evidence": evidence.strip(),
                        "notes": notes.strip(),
                    }
                )
                _notify(f"Inspection record added · {location.strip()} · {result}")
    else:
        st.error("Site work is blocked until every required readiness check is confirmed.")

    st.subheader("Recorded locations")
    if findings:
        _entry_rows(
            findings,
            [
                ("Project", lambda r: r.get("project")),
                ("Location", lambda r: r["location"]),
                ("Inspected by", lambda r: r["inspector"]),
                ("Result", lambda r: r["result"]),
                ("Evidence", lambda r: r["evidence"]),
                ("Notes", lambda r: r["notes"]),
            ],
            [1.5, 1.6, 1.4, 1.5, 1.6, 2.2],
            _edit_finding,
            "finding",
        )
    else:
        st.info("No inspection records yet.")


def _finance() -> None:
    st.title("Finance")
    st.write("Separate customer receipts from supplier payments and invoices.")
    rows = _data()["transactions"]
    received = sum(row["amount"] for row in rows if row["type"] == "Customer receipt" and row["status"] == "Received")
    supplier_pending = sum(
        abs(row["amount"])
        for row in rows
        if row["type"] == "Supplier invoice" and row["status"] not in {"Paid", "Rejected"}
    )
    invoiced = sum(
        row["amount"]
        for row in rows
        if row["type"] == "Customer invoice" and row["status"] not in {"Received", "Paid"}
    )
    metrics = st.columns(3)
    metrics[0].metric("Customer receipts", _money(received))
    metrics[1].metric("Supplier payments pending", _money(supplier_pending))
    metrics[2].metric("Customer invoices due", _money(invoiced))
    _finance_table()

    with st.form("transaction_form", clear_on_submit=True):
        st.subheader("Record a transaction")
        project = _project_picker("Project", "finance_project")
        kind = st.selectbox("Transaction type", ["Customer receipt", "Customer invoice", "Supplier invoice", "Supplier payment"])
        party = st.text_input("Customer / supplier")
        reference = st.text_input("Invoice or payment reference")
        amount = st.number_input("Amount (PKR)", min_value=0.0, step=1000.0)
        status = st.selectbox("Status", ["Pending", "Submitted", "Received", "Approved", "Paid", "Awaiting goods receipt"])
        when = st.date_input("Date / due date", value=None, format="DD/MM/YYYY")
        submitted = st.form_submit_button("Record transaction", type="primary")
    if submitted:
        if not party.strip() or not reference.strip() or amount <= 0:
            st.error("Enter the party, reference, and a positive amount.")
        else:
            is_outgoing = kind in {"Supplier invoice", "Supplier payment"}
            rows.append(
                {
                    "project": project,
                    "type": kind,
                    "party": party.strip(),
                    "reference": reference.strip(),
                    "date": when.strftime("%d %b %Y") if when else "To be confirmed",
                    "amount": -amount if is_outgoing else amount,
                    "status": status,
                }
            )
            _notify(f"{kind} recorded · {party.strip()} · {_money(amount)}")

    st.caption("Tracking only—no bank, payment processor, or accounting system is connected.")


# ---------------------------------------------------------------------------
# Entry lists with an Edit button on each row
# ---------------------------------------------------------------------------

def _approval_missing(status: str, approved_by: str) -> bool:
    """Every purchase past "Request pending approval" needs the budget approver (the CEO) recorded."""
    return status != "Request pending approval" and not approved_by.strip()


_APPROVAL_ERROR = "Enter who approved this purchase (budget approval from the CEO) before moving it past pending approval."

_PURCHASE_STATUS = [
    "Request pending approval", "PO approved", "In transit", "Awaiting delivery",
    "Received — inspection pending", "Received and inspected", "Overdue",
]
_TRANSACTION_TYPES = ["Customer receipt", "Customer invoice", "Supplier invoice", "Supplier payment"]
_TRANSACTION_STATUS = ["Pending", "Submitted", "Received", "Approved", "Paid", "Awaiting goods receipt"]
_INSPECTION_RESULTS = ["Pass", "Finding requires review", "Not accessible"]


def _parse_date(text: str | date | None) -> date | None:
    if isinstance(text, date):
        return text
    try:
        return datetime.strptime(str(text), "%d %b %Y").date()
    except ValueError:
        return None


def _date_text(value: date | None) -> str:
    return value.strftime("%d %b %Y") if value else "To be confirmed"


def _index_of(options: list, current, default: int = 0) -> int:
    return options.index(current) if current in options else default


def _entry_rows(records: list, columns: list, widths: list, on_edit, key: str, on_delete=None,
                describe=None) -> None:
    """Show records as rows, each with an Edit button that opens a dialog (and optionally Delete)."""
    extra = [0.5, 0.5] if on_delete else [0.5]
    header = st.columns([*widths, *extra], vertical_alignment="bottom")
    for col, (label, _) in zip(header, columns):
        col.markdown(f"**{label}**")
    for index, record in enumerate(records):
        cols = st.columns([*widths, *extra], vertical_alignment="center")
        for col, (_, value) in zip(cols, columns):
            col.write(value(record) or "—")
        edit_col = cols[-2] if on_delete else cols[-1]
        if edit_col.button("", icon=":material/edit:", help="Edit this entry", type="tertiary",
                           key=f"{key}_edit_{index}"):
            on_edit(index)
        if on_delete:
            rid = str(record.get("id", index))
            with cols[-1].popover("", icon=":material/delete:", help="Delete this entry", type="tertiary",
                                  key=f"{key}_delete_{rid}"):
                st.write(f"Delete **{describe(record) if describe else 'this entry'}**? This can't be undone.")
                st.button("Yes, delete", type="primary", icon=":material/delete:", key=f"{key}_confirm_{rid}",
                          on_click=on_delete, args=(rid,))


@st.dialog("Edit purchase request / order", width="large")
def _edit_purchase(index: int) -> None:
    row = _data()["procurement"][index]
    with st.form("edit_purchase"):
        project = _project_picker("Project", "edit_purchase_project", row.get("project", ""))
        cols = st.columns(2)
        item = cols[0].text_input("Item / service", value=row["item"])
        supplier = cols[1].text_input("Supplier", value=row["supplier"])
        cols = st.columns(3)
        po = cols[0].text_input("PO / request number", value=row["po"])
        due = cols[1].date_input("Expected delivery", value=_parse_date(row["due"]), format="DD/MM/YYYY")
        value = cols[2].number_input("Estimated value (PKR)", min_value=0.0, step=1000.0, value=float(row["value"]))
        cols = st.columns(3)
        status = cols[0].selectbox("Status", _PURCHASE_STATUS, index=_index_of(_PURCHASE_STATUS, row["status"]))
        approved_by = cols[1].text_input("Approved by (budget approval)", value=row.get("approved_by", ""))
        approved_on = cols[2].date_input("Approval date", value=row.get("approved_on"), format="DD/MM/YYYY")
        receiver = st.text_input("Received / updated by", value=row.get("receiver", ""))
        saved = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
    st.markdown("**Purchase documents**")
    _files_panel(row.setdefault("attachments", []), f"purchase_dialog_{row.get('id', index)}")
    if saved:
        if not item.strip():
            st.error("Enter an item or service.")
        elif status.startswith("Received") and not receiver.strip():
            st.error("Enter who received the goods.")
        elif _approval_missing(status, approved_by):
            st.error(_APPROVAL_ERROR)
        else:
            row.update(project=project, item=item.strip(), supplier=supplier.strip() or "Supplier to be confirmed",
                       po=po.strip(), due=_date_text(due), value=value, status=status, receiver=receiver.strip(),
                       approved_by=approved_by.strip(),
                       approved_on=(approved_on or date.today()) if approved_by.strip() else None)
            _notify(f"Purchase updated · {row['item']}")


@st.dialog("Edit transaction", width="large")
def _edit_transaction(index: int) -> None:
    row = _data()["transactions"][index]
    with st.form("edit_transaction"):
        project = _project_picker("Project", "edit_transaction_project", row.get("project", ""))
        cols = st.columns(2)
        kind = cols[0].selectbox("Transaction type", _TRANSACTION_TYPES, index=_index_of(_TRANSACTION_TYPES, row["type"]))
        party = cols[1].text_input("Customer / supplier", value=row["party"])
        cols = st.columns(2)
        reference = cols[0].text_input("Invoice or payment reference", value=row["reference"])
        amount = cols[1].number_input("Amount (PKR)", min_value=0.0, step=1000.0, value=float(abs(row["amount"])))
        cols = st.columns(2)
        status = cols[0].selectbox("Status", _TRANSACTION_STATUS, index=_index_of(_TRANSACTION_STATUS, row["status"]))
        when = cols[1].date_input("Date / due date", value=_parse_date(row["date"]), format="DD/MM/YYYY")
        saved = st.form_submit_button("Save changes", type="primary")
    if saved:
        if not party.strip() or not reference.strip() or amount <= 0:
            st.error("Enter the party, reference, and a positive amount.")
        else:
            outgoing = kind in {"Supplier invoice", "Supplier payment"}
            row.update(project=project, type=kind, party=party.strip(), reference=reference.strip(),
                       amount=-amount if outgoing else amount, status=status, date=_date_text(when))
            _notify(f"Transaction updated · {row['party']} · {_money(amount)}")


@st.dialog("Edit inspection record", width="large")
def _edit_finding(index: int) -> None:
    row = _data()["findings"][index]
    with st.form("edit_finding"):
        project = _project_picker("Project", "edit_finding_project", row.get("project", ""))
        cols = st.columns(2)
        location = cols[0].text_input("Location / equipment ID", value=row["location"])
        inspector = cols[1].text_input("Inspected by", value=row["inspector"])
        cols = st.columns(2)
        result = cols[0].selectbox("Result", _INSPECTION_RESULTS, index=_index_of(_INSPECTION_RESULTS, row["result"]))
        evidence = cols[1].text_input("Evidence reference", value=row["evidence"])
        notes = st.text_input("Notes", value=row["notes"])
        saved = st.form_submit_button("Save changes", type="primary")
    if saved:
        if not location.strip() or not inspector.strip() or not evidence.strip():
            st.error("Location, inspector and evidence reference are required.")
        else:
            row.update(project=project or "—", location=location.strip(), inspector=inspector.strip(),
                       result=result, evidence=evidence.strip(), notes=notes.strip())
            _notify(f"Inspection record updated · {row['location']}")


@st.dialog("Edit design item", width="large")
def _edit_design_item(item_id: int) -> None:
    item = next(i for i in _data()["design_items"] if i["id"] == item_id)
    disciplines = _with_current(_merged_options(_DISCIPLINES, {i["discipline"] for i in _data()["design_items"]}),
                                item["discipline"])
    with st.form("edit_design_item"):
        cols = st.columns(2)
        discipline = cols[0].selectbox("Type", disciplines, index=_index_of(disciplines, item["discipline"]),
                                       accept_new_options=True)
        name = cols[1].text_input("Design item", value=item["name"])
        description = st.text_area("Description / design change", value=item["description"], height=90)
        cols = st.columns(3)
        revision = cols[0].text_input("Drawing no. / revision", value=item["revision"])
        lead = cols[1].text_input("Lead", value=item["lead"])
        status = cols[2].selectbox("Review status", _DESIGN_STATUS, index=_index_of(_DESIGN_STATUS, item["status"]))
        saved = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
    st.markdown("**Drawings / files**")
    _files_panel(item.setdefault("attachments", []), f"design_dialog_{item['id']}")
    if saved:
        if not discipline or not name.strip() or not lead.strip():
            st.error("Enter the type, the design item and its lead.")
        else:
            item.update(discipline=discipline.strip(), name=name.strip(), description=description.strip(),
                        revision=revision.strip(), lead=lead.strip(), status=status)
            _notify(f"Design item updated · {item['name']}")


@st.dialog("Edit BOQ line", width="large")
def _edit_boq_line(line_id: int) -> None:
    line = next(l for l in _data()["boq"] if l["id"] == line_id)
    items = {item["id"]: item for item in _design_items(line["project_id"])}
    item_ids = list(items)
    categories = _with_current(_merged_options(_DISCIPLINES, {l["category"] for l in _data()["boq"]}), line["category"])
    units = _with_current(_UNITS, line["unit"])
    with st.form("edit_boq_line"):
        cols = st.columns(2)
        design_id = cols[0].selectbox("Design item", item_ids, index=_index_of(item_ids, line.get("design_item_id"), None),
                                      format_func=lambda i: f"{items[i]['name']} · {items[i]['discipline']}",
                                      placeholder="Not linked")
        category = cols[1].selectbox("Category", categories, index=_index_of(categories, line["category"]),
                                     accept_new_options=True)
        cols = st.columns(2)
        description = cols[0].text_input("Item description", value=line["description"])
        make = cols[1].text_input("Make / model", value=line["make"])
        cols = st.columns(3)
        qty = cols[0].number_input("Quantity", min_value=0.0, step=1.0, value=float(line["qty"]))
        unit = cols[1].selectbox("Unit", units, index=_index_of(units, line["unit"]), accept_new_options=True)
        rate = cols[2].number_input("Unit rate (PKR)", min_value=0.0, step=100.0, value=float(line["rate"]))
        saved = st.form_submit_button("Save changes", type="primary")
    if saved:
        if not description.strip() or qty <= 0:
            st.error("Enter the item description and a quantity above zero.")
        else:
            line.update(design_item_id=design_id, category=(category or "Other").strip(),
                        description=description.strip(), make=make.strip(), qty=qty, unit=unit or "Nos", rate=rate)
            _notify(f"BOQ line updated · {line['description']}")



# ---------------------------------------------------------------------------
# Backup / restore (all entries live only in the browser session)
# ---------------------------------------------------------------------------


def _to_json(value):
    if isinstance(value, bytes):
        return {"__bytes__": base64.b64encode(value).decode()}
    if isinstance(value, datetime):
        return {"__date__": value.date().isoformat()}
    if isinstance(value, date):
        return {"__date__": value.isoformat()}
    if isinstance(value, dict):
        return {str(k): _to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json(v) for v in value]
    return value


def _from_json(value):
    if isinstance(value, dict):
        if set(value) == {"__bytes__"}:
            return base64.b64decode(value["__bytes__"])
        if set(value) == {"__date__"}:
            return date.fromisoformat(value["__date__"])
        return {k: _from_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_json(v) for v in value]
    return value


def _restore_backup() -> None:
    upload = st.session_state.get("projectflow_restore_file")
    if upload is None:
        return
    try:
        restored = _from_json(json.loads(upload.getvalue()))
        lifecycle = {int(k): v for k, v in restored.get("lifecycle", {}).items()}
    except (ValueError, TypeError, AttributeError):
        st.session_state.projectflow_error = "That file is not a ProjectFlow backup."
        return
    data = _data()
    added = 0
    for collection in _LIST_COLLECTIONS:
        current = {str(row.get("id")): row for row in data[collection] if "id" in row}
        for row in restored.get(collection, []):
            existing = current.get(str(row.get("id")))
            if existing is not None:
                existing.update(row)
            else:
                data[collection].append(row)
                added += 1
    for project_id, record in lifecycle.items():
        data["lifecycle"].setdefault(project_id, {}).update(record)
    _save_changes()
    st.session_state.projectflow_notice = f"Backup restored · {added} entries added, existing entries kept."


def _with_file_contents(data: dict, engine) -> dict:
    copy = deepcopy(data)
    for attachment in _iter_attachments(copy):
        if "data" not in attachment and attachment.get("id"):
            attachment["data"] = db.read_attachment(attachment["id"], engine)
    return copy


def backup_controls() -> None:
    """Sidebar: download all entries (with attachments) and restore them later."""
    with st.expander("Backup / restore", icon=":material/backup:"):
        st.caption("Download every entry and file as one backup file. "
                   "Restoring adds entries from a backup and keeps the existing ones.")
        st.download_button(
            "Download backup",
            data=lambda data=_data(), engine=db.engine(): json.dumps(_to_json(_with_file_contents(data, engine))),
            file_name=f"projectflow-backup-{date.today().isoformat()}.json",
            mime="application/json",
            icon=":material/download:",
            on_click="ignore",
            width="stretch",
        )
        st.file_uploader("Restore from backup", type="json", key="projectflow_restore_file")
        st.button("Restore", icon=":material/restore:", width="stretch", on_click=_restore_backup)


def render(view: str) -> None:
    """Render the selected ProjectFlow page."""
    _data()
    st.caption("AUTOMATE INTERNATIONAL  ·  PROJECTFLOW")
    st.divider()
    db_error = st.session_state.pop("projectflow_db_error", None)
    if db_error:
        st.error("Could not reach the database, so changes are not being saved right now. "
                 f"Details: {db_error[:300]}")
    elif not db.is_permanent():
        st.warning("No permanent database is connected. Entries are saved to a temporary file that is "
                   "erased when the app restarts. Add the database URL to the app's secrets to keep them.")
    notice = st.session_state.pop("projectflow_notice", None)
    if notice:
        st.success(notice)
    error = st.session_state.pop("projectflow_error", None)
    if error:
        st.error(error)
    if view == "Dashboard":
        _dashboard()
    elif view == "Projects":
        _projects()
    elif view == "Inquiry tracker":
        _tracker()
    elif view == "BOQ":
        _boq()
    elif view == "Design & reviews":
        _design()
    elif view == "Procurement":
        _procurement()
    elif view == "Inspection & delivery":
        _inspection()
    elif view == "Finance":
        _finance()
    elif view == "Project costs":
        _costs()
