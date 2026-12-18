"""Demo project lifecycle views for Automate ProjectFlow."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime

import pandas as pd
import streamlit as st


_INITIAL_DATA = {
    "projects": [],
    "procurement": [],
    "transactions": [],
    "findings": [],
    "design_items": [],
    "boq": [],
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
_COMMENT_FIELDS = [
    ("project", "Project"),
    ("customer", "Customer"),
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
    st.rerun()


def _saved_projects() -> list[dict]:
    return [row for row in _data()["projects"] if row.get("saved")]


def _project_picker(label: str, key: str) -> str:
    names = [row["project"] for row in _saved_projects()]
    choice = st.selectbox(label, names, index=None, placeholder="Select a project (optional)", key=key)
    return choice or ""


def _money(amount: float) -> str:
    return f"USD {abs(amount):,.0f}"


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
            "stage": _PROJECT_STAGES[0],
            "progress": 0,
            "target_delivery": date.today(),
            "health": _HEALTH_OPTIONS[0],
            "comments": {},
            "saved": False,
        }
    )


def _draft_values(project_id: int) -> dict:
    """Current (possibly unsaved) values of a row's widgets."""
    get = lambda field: st.session_state.get(_field_key(project_id, field))
    comments = {
        field: str(get(f"comment_{field}") or "").strip()
        for field, _ in _COMMENT_FIELDS
    }
    return {
        "project": str(get("project") or "").strip(),
        "customer": str(get("customer") or "").strip(),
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
    st.session_state.projectflow_notice = f"{row['project'] or 'Blank project row'} deleted."
    if row.get("saved"):
        _log(f"Project deleted · {row['project']}")


def _with_current(options: list, current) -> list:
    return options if current in options or current in (None, "") else [*options, current]


_ROW_WIDTHS = [2.6, 2.4, 2.2, 1.1, 1.6, 1.6, 1.9]


def _merged_options(base: list[str], extra) -> list[str]:
    """Base options first, then any extra values users have saved, without duplicates."""
    return list(dict.fromkeys([*base, *sorted(v for v in extra if v)]))


def _stored_values(row: dict) -> dict:
    stored = {k: row[k] for k in ("project", "customer", "stage", "progress", "health")}
    stored["target_delivery"] = _delivery_date(row["target_delivery"])
    stored["comments"] = row.get("comments", {})
    return stored


def _project_editor_rows() -> None:
    projects = _data()["projects"]
    saved = [r for r in projects if r["saved"]]
    project_names = sorted({r["project"] for r in saved if r["project"]})
    customers = _merged_options(sorted(_PAKISTAN_CLIENTS), {r["customer"] for r in saved})
    stages = _merged_options(_PROJECT_STAGES, {r["stage"] for r in saved})

    header = st.columns(_ROW_WIDTHS, vertical_alignment="bottom")
    for col, label in zip(header, ["Project", "Customer", "Stage", "Progress", "Target delivery", "Health", ""]):
        col.markdown(f"**{label}**")

    if not projects:
        st.info("No projects yet. Use **Add new project** to create one.")
        return

    for row in projects:
        pid = row["id"]
        cols = st.columns(_ROW_WIDTHS, vertical_alignment="center")
        common = {"label_visibility": "collapsed"}
        name_options = _with_current(project_names, row["project"])
        cols[0].selectbox(
            "Project", name_options,
            index=name_options.index(row["project"]) if row["project"] else None,
            placeholder="Select or type a project",
            accept_new_options=True, key=_field_key(pid, "project"), **common,
        )
        customer_options = _with_current(customers, row["customer"])
        cols[1].selectbox(
            "Customer", customer_options,
            index=customer_options.index(row["customer"]) if row["customer"] else None,
            placeholder="Select or type a customer",
            accept_new_options=True, key=_field_key(pid, "customer"), **common,
        )
        stage_options = _with_current(stages, row["stage"])
        cols[2].selectbox(
            "Stage", stage_options,
            index=stage_options.index(row["stage"]) if row["stage"] else None,
            placeholder="Select or type a stage",
            accept_new_options=True, key=_field_key(pid, "stage"), **common,
        )
        progress_options = sorted(_with_current(_PROGRESS_OPTIONS, row["progress"]))
        cols[3].selectbox(
            "Progress", progress_options,
            index=progress_options.index(row["progress"]),
            format_func=lambda v: f"{v}%",
            key=_field_key(pid, "progress"), **common,
        )
        cols[4].date_input(
            "Target delivery", _delivery_date(row["target_delivery"]),
            format="DD/MM/YYYY", key=_field_key(pid, "target_delivery"), **common,
        )
        cols[5].selectbox(
            "Health", _HEALTH_OPTIONS,
            index=_HEALTH_OPTIONS.index(row["health"]) if row["health"] in _HEALTH_OPTIONS else 0,
            key=_field_key(pid, "health"), **common,
        )

        saved_comments = row.get("comments", {})
        with cols[6].container(horizontal=True, gap="small"):
            with st.popover(
                str(len(saved_comments)) if saved_comments else "",
                icon=":material/comment:",
                help="Comments on this row",
                key=f"project_{pid}_comments",
            ):
                st.markdown(f"**Comments · {row['project'] or 'New project'}**")
                st.caption("Add a note against any column. Click save on the row to keep them.")
                for field, label in _COMMENT_FIELDS:
                    st.text_area(
                        label,
                        value=saved_comments.get(field, ""),
                        height=68,
                        placeholder=f"Comment on {label.lower()} (optional)",
                        key=_field_key(pid, f"comment_{field}"),
                    )
            dirty = not row["saved"] or _draft_values(pid) != _stored_values(row)
            st.button(
                "", icon=":material/save:", key=f"project_{pid}_save",
                help="Save changes" if dirty else "No unsaved changes",
                type="primary" if dirty else "secondary",
                on_click=_save_project_row, args=(pid,),
            )
            st.button(
                "", icon=":material/delete:", key=f"project_{pid}_delete",
                help="Delete this project",
                on_click=_delete_project, args=(pid,),
            )


def _comment_summary(comments: dict) -> str:
    labels = dict(_COMMENT_FIELDS)
    return " · ".join(f"{labels[field]}: {text}" for field, text in comments.items() if text)


def _project_status_table() -> None:
    rows = [
        {
            "Project": project["project"],
            "Customer": project["customer"],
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


def _procurement_table() -> None:
    rows = _data()["procurement"]
    if not rows:
        st.info("No purchase orders or requests yet. Add one below.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Project": row.get("project") or "—",
                    "Item": row["item"],
                    "Supplier": row["supplier"],
                    "PO / request no.": row["po"] or "—",
                    "Expected": row["due"],
                    "Value": _money(row["value"]),
                    "Received by": row.get("receiver") or "—",
                    "Status": row["status"],
                }
                for row in rows
            ]
        ),
        hide_index=True,
        width="stretch",
    )


def _finance_table() -> None:
    rows = _data()["transactions"]
    if not rows:
        st.info("No transactions yet. Record one below.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Project": row.get("project") or "—",
                    "Transaction": row["type"],
                    "Payer / payee": row["party"],
                    "Reference": row["reference"],
                    "Date / due": row["date"],
                    "Amount": ("+" if row["amount"] > 0 else "−") + _money(row["amount"]),
                    "Status": row["status"],
                }
                for row in rows
            ]
        ),
        hide_index=True,
        width="stretch",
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
    st.caption("Pick a value from each dropdown, or type a new project, customer or stage. "
               "Use the comment icon to add notes against any column, then click save to keep the row. "
               "Changes are temporary to this demo session.")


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
    return [
        {
            "name": upload.name,
            "type": upload.type or "application/octet-stream",
            "size": upload.size,
            "data": upload.getvalue(),
            "uploaded": date.today(),
            "by": st.session_state.get("user", ""),
        }
        for upload in uploads or []
    ]


def _remove_attachment(files: list, index: int) -> None:
    if 0 <= index < len(files):
        removed = files.pop(index)
        st.session_state.projectflow_notice = f"Attachment removed · {removed['name']}"


def _attachment_list(files: list, key: str) -> None:
    """Each attachment as a download button (saves the file to the PC) with a remove button."""
    if not files:
        return
    for index, file in enumerate(files):
        left, right = st.columns([12, 1], vertical_alignment="center")
        left.download_button(
            f"{file['name']}  ·  {_file_size(file['size'])}  ·  {file['uploaded'].strftime('%d %b %Y')}",
            data=file["data"],
            file_name=file["name"],
            mime=file["type"],
            icon=":material/download:",
            type="tertiary",
            on_click="ignore",
            key=f"{key}_download_{index}",
        )
        right.button(
            "",
            icon=":material/close:",
            help="Remove this attachment",
            type="tertiary",
            key=f"{key}_remove_{index}",
            on_click=_remove_attachment,
            args=(files, index),
        )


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
        ("channel", "Received via", "select", ["Email", "Phone", "Site visit", "Tender / portal", "Other"]),
        ("reference", "Inquiry reference", "text"),
    ]),
    ("architecture", "System architecture", "Date", "Prepared by", [
        ("summary", "Architecture summary", "textarea"),
    ]),
    ("boq", "BOQ", "Date", "Prepared by", []),
    ("boq_approval", "BOQ approval", "Approval date", "Approved by", []),
    ("drawings", "Drawings", "Date", "Prepared by", []),
    ("cost_sheet", "Cost sheet", "Date", "Prepared by", [
        ("total_cost", "Total cost (USD)", "money"),
    ]),
    ("margin", "Profit margin", "Date", "Approved by", [
        ("margin_pct", "Profit margin (%)", "percent"),
    ]),
    ("submission", "Proposal submission", "Submission date", "Submitted by", [
        ("submitted_to", "Submitted to", "text"),
        ("proposal_ref", "Proposal reference", "text"),
        ("quoted_value", "Quoted value (USD)", "money"),
    ]),
    ("po", "Purchase order (PO)", "PO date", "Followed up by", [
        ("po_status", "PO status", "select", ["Awaiting", "Received", "On hold", "Lost"]),
        ("po_number", "PO number", "text"),
        ("po_value", "PO value (USD)", "money"),
    ]),
    ("procurement", "Procurement", "Date", "Responsible", []),
    ("budget", "Budget approval", "Approval date", "Approved by", [
        ("budget_amount", "Approved budget (USD)", "money"),
    ]),
    ("site_visits", "Site visits", "Date", "Responsible", []),
    ("delivery", "Delivery", "Delivery date", "Delivered by", [
        ("received_by", "Received by (customer)", "text"),
        ("acceptance", "Customer acceptance", "select", ["Pending", "Accepted", "Accepted with remarks", "Rejected"]),
    ]),
]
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


def _quoted_price(cost: float, margin_pct: float) -> float:
    return cost / (1 - margin_pct / 100) if cost and margin_pct < 100 else cost


def _boq_lines(project_id: int) -> list[dict]:
    return [line for line in _data()["boq"] if line["project_id"] == project_id]


def _boq_total(project_id: int) -> float:
    return sum(line["qty"] * line["rate"] for line in _boq_lines(project_id))


def _design_items(project_id: int) -> list[dict]:
    return [item for item in _data()["design_items"] if item["project_id"] == project_id]


def _stage_summary(project: dict, key: str) -> None:
    """Read-only figures pulled from the other pages for a stage."""
    pid = project["id"]
    if key == "boq":
        lines = _boq_lines(pid)
        st.caption(f"BOQ lines: **{len(lines)}** · BOQ total: **{_money(_boq_total(pid))}** · "
                   "add or change lines on the **BOQ** page.")
    elif key == "drawings":
        items = _design_items(pid)
        files = sum(len(item["attachments"]) for item in items)
        st.caption(f"Design items: **{len(items)}** · drawings attached to them: **{files}** · "
                   "manage them on **Design & reviews**.")
    elif key == "cost_sheet":
        st.caption(f"For reference, BOQ total: **{_money(_boq_total(pid))}**")
    elif key == "margin":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        margin = _stage(pid, "margin").get("margin_pct", 0.0)
        st.caption(f"Cost: **{_money(cost)}** · at **{margin:g}%** margin the quoted price is "
                   f"**{_money(_quoted_price(cost, margin))}**")
    elif key == "submission":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        margin = _stage(pid, "margin").get("margin_pct", 0.0)
        if cost:
            st.caption(f"Suggested quote from the cost sheet and margin: **{_money(_quoted_price(cost, margin))}**")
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
        return st.number_input(label, min_value=0.0, step=1000.0, value=float(current or 0), key=key)
    if kind == "percent":
        return st.number_input(label, min_value=0.0, max_value=99.0, step=0.5, value=float(current or 0), key=key)
    options = spec[3]
    return st.selectbox(label, options, index=options.index(current) if current in options else 0, key=key)


def _stage_form(project: dict, key: str, title: str, date_label: str, person_label: str, fields: list) -> None:
    pid = project["id"]
    record = _stage(pid, key)
    form = f"lifecycle_{pid}_{key}"
    version = _form_version(form)
    k = lambda name: f"{form}_{name}_{version}"
    with st.form(f"{form}_form_{version}"):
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
        submitted = st.form_submit_button("Save stage", type="primary")
    if submitted:
        if status == "Done" and key == "boq_approval" and not person:
            st.error("Enter who approved the BOQ before marking it done.")
            return
        record.update(status=status, date=when, person=person, notes=notes, **values)
        record.setdefault("attachments", []).extend(_files_from_upload(uploads))
        _reset_form(form)
        _sync_project_progress(pid)
        _notify(f"{project['project']} · {title} · {status.lower()}")


def _site_visits(project: dict) -> None:
    pid = project["id"]
    visits = _stage(pid, "site_visits").setdefault("visits", [])
    for index, visit in enumerate(visits):
        with st.container(border=True):
            st.markdown(f"**Visit {index + 1} · {visit['date'].strftime('%d %b %Y') if visit['date'] else 'No date'}"
                        f" · {visit['by']}**  \n{visit['purpose']}")
            if visit["notes"]:
                st.caption(visit["notes"])
            _attachment_list(visit["attachments"], f"visit_{pid}_{index}")
    form = f"site_visit_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**Add a site visit**")
        cols = st.columns(2)
        when = cols[0].date_input("Visit date", value=date.today(), format="DD/MM/YYYY", key=f"{form}_date_{version}")
        by = cols[1].text_input("Visited by", key=f"{form}_by_{version}").strip()
        purpose = st.text_input("Purpose", key=f"{form}_purpose_{version}").strip()
        notes = st.text_area("Observations / notes", height=80, key=f"{form}_notes_{version}").strip()
        uploads = st.file_uploader("Attach files from PC (photos, reports)", accept_multiple_files=True,
                                   key=f"{form}_files_{version}")
        submitted = st.form_submit_button("Add visit")
    if submitted:
        if not by or not purpose:
            st.error("Enter who visited and the purpose of the visit.")
            return
        visits.append({"date": when, "by": by, "purpose": purpose, "notes": notes,
                       "attachments": _files_from_upload(uploads)})
        _reset_form(form)
        _notify(f"{project['project']} · site visit added · {purpose}")


def _tracker() -> None:
    st.title("Inquiry tracker")
    st.write("Follow each inquiry from the first contact to delivery. Save each stage as it moves forward.")
    project = _select_project("tracker_project")
    if project is None:
        return
    pid = project["id"]

    statuses = {key: _stage_status(pid, key) for key, *_ in _LIFECYCLE}
    closed = sum(status in _CLOSED for status in statuses.values())
    current = next((title for key, title, *_ in _LIFECYCLE if statuses[key] not in _CLOSED), "Completed")
    cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
    po = _stage(pid, "po")
    metrics = st.columns(4)
    metrics[0].metric("Current stage", current)
    metrics[1].metric("BOQ total", _money(_boq_total(pid)))
    metrics[2].metric("Quoted value", _money(_stage(pid, "submission").get("quoted_value", 0.0)))
    metrics[3].metric("PO", po.get("po_status", "Awaiting"),
                      _money(po["po_value"]) if po.get("po_value") else None, delta_color="off")
    st.progress(closed / len(_LIFECYCLE), text=f"{closed} of {len(_LIFECYCLE)} stages closed")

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

    st.subheader("Stages")
    for number, (key, title, date_label, person_label, fields) in enumerate(_LIFECYCLE, start=1):
        status = statuses[key]
        with st.expander(f"{number}. {title}  —  {status}", icon=_STATUS_ICONS[status],
                         expanded=title == current):
            _stage_summary(project, key)
            if key == "site_visits":
                _site_visits(project)
            _attachment_list(_lifecycle(pid).get(key, {}).get("attachments", []), f"stage_{pid}_{key}")
            _stage_form(project, key, title, date_label, person_label, fields)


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
            head, actions = st.columns([12, 1], vertical_alignment="center")
            head.markdown(f"**{item['name']}** · {item['discipline']} · :blue-badge[{item['status']}]")
            actions.button("", icon=":material/delete:", help="Delete this design item", type="tertiary",
                           key=f"design_delete_{item['id']}", on_click=_delete_design_item, args=(item["id"],))
            details = [f"Lead: **{item['lead']}**"]
            if item["revision"]:
                details.append(f"Drawing / rev: **{item['revision']}**")
            details.append(f"BOQ lines: **{len(lines)}** ({_money(sum(l['qty'] * l['rate'] for l in lines))})")
            st.caption(" · ".join(details))
            if item["description"]:
                st.write(item["description"])
            _attachment_list(item["attachments"], f"design_{item['id']}")
            update_form = f"design_update_{item['id']}"
            version = _form_version(update_form)
            with st.expander("Update status / add revision or drawings"):
                with st.form(f"{update_form}_{version}"):
                    cols = st.columns(3)
                    new_status = cols[0].selectbox("Review status", _DESIGN_STATUS,
                                                   index=_DESIGN_STATUS.index(item["status"]),
                                                   key=f"{update_form}_status_{version}")
                    new_revision = cols[1].text_input("Drawing no. / revision", value=item["revision"],
                                                      key=f"{update_form}_rev_{version}").strip()
                    new_lead = cols[2].text_input("Lead", value=item["lead"], key=f"{update_form}_lead_{version}").strip()
                    uploads = st.file_uploader("Attach more files from PC", accept_multiple_files=True,
                                               key=f"{update_form}_files_{version}")
                    saved = st.form_submit_button("Save changes", type="primary")
                if saved:
                    item.update(status=new_status, revision=new_revision, lead=new_lead or item["lead"])
                    item["attachments"].extend(_files_from_upload(uploads))
                    _reset_form(update_form)
                    _notify(f"{project['project']} · {item['name']} · {new_status.lower()}")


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
    approval = _lifecycle(pid).get("boq_approval", {})

    metrics = st.columns(3)
    metrics[0].metric("BOQ lines", str(len(lines)))
    metrics[1].metric("BOQ total", _money(_boq_total(pid)))
    if approval.get("status") == "Done":
        when = approval.get("date")
        metrics[2].metric("BOQ approval", "Approved",
                          f"{approval.get('person', '')}{' · ' + when.strftime('%d %b %Y') if when else ''}",
                          delta_color="off")
    else:
        metrics[2].metric("BOQ approval", approval.get("status", "Not started"))
        st.caption("Record who approved the BOQ in the **Inquiry tracker** (stage 4, BOQ approval).")

    if lines:
        for line in lines:
            cols = st.columns([3, 2.2, 1, 0.8, 1.3, 1.4, 0.5], vertical_alignment="center")
            item = items.get(line.get("design_item_id"))
            cols[0].markdown(f"**{line['description']}**" + (f"  \n{line['make']}" if line["make"] else ""))
            cols[1].caption(f"{line['category']}" + (f" · {item['name']}" if item else ""))
            cols[2].write(f"{line['qty']:g}")
            cols[3].write(line["unit"])
            cols[4].write(_money(line["rate"]))
            cols[5].write(f"**{_money(line['qty'] * line['rate'])}**")
            cols[6].button("", icon=":material/delete:", help="Remove this line", type="tertiary",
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
        rate = cols[2].number_input("Unit rate (USD)", min_value=0.0, step=100.0, key=f"{form}_rate_{version}")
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
            receiver = st.text_input("Received / updated by")
            submitted = st.form_submit_button("Save status", type="primary")
        if submitted:
            row = options[selected]
            if receipt_status.startswith("Received") and not receiver.strip():
                st.error("Enter who received the goods. The receipt is marked incomplete until a receiver is recorded.")
            else:
                row["status"] = receipt_status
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
        value = st.number_input("Estimated value (USD)", min_value=0.0, step=100.0)
        submitted = st.form_submit_button("Add request")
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
                    "status": "Request pending approval",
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
        st.dataframe(pd.DataFrame(findings), hide_index=True, width="stretch")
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
        amount = st.number_input("Amount (USD)", min_value=0.0, step=100.0)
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


def render(view: str) -> None:
    """Render the selected ProjectFlow page."""
    _data()
    st.caption("AUTOMATE INTERNATIONAL  ·  PROJECTFLOW DEMO")
    st.divider()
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
