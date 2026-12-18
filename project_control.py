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
    "design_updates": [],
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

_PROJECT_STAGES = [
    "PO review & kickoff",
    "Design & reviews",
    "Procurement",
    "Integration & testing",
    "Site inspection",
    "Delivery & closeout",
]


def _data() -> dict:
    if "projectflow_demo_data" not in st.session_state:
        st.session_state.projectflow_demo_data = deepcopy(_INITIAL_DATA)
    return st.session_state.projectflow_demo_data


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
    pending += [
        {"Item": f"Design update · {row['description']}", "Project": row.get("project") or "—", "Status": row["status"]}
        for row in _data()["design_updates"]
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


def _design() -> None:
    st.title("Design & reviews")
    st.write("Record design changes and revisions, and track their review status.")

    with st.form("design_update_form", clear_on_submit=True):
        st.subheader("Add a design update")
        project = _project_picker("Project", "design_project")
        description = st.text_input("Update or design change")
        revision = st.text_input("Drawing / revision (optional)")
        owner = st.text_input("Owner")
        status = st.selectbox("Review status", ["Under review", "Approved", "Needs changes"])
        submitted = st.form_submit_button("Record update", type="primary")
    if submitted:
        if not description.strip() or not owner.strip():
            st.error("Enter the design update and its owner before recording it.")
        else:
            _data()["design_updates"].append(
                {
                    "project": project,
                    "description": description.strip(),
                    "revision": revision.strip(),
                    "owner": owner.strip(),
                    "status": status,
                }
            )
            _notify(f"Design update recorded · {description.strip()}")

    updates = _data()["design_updates"]
    st.subheader("Design register")
    if not updates:
        st.info("No design updates recorded yet.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Project": row.get("project") or "—",
                    "Update": row["description"],
                    "Revision": row.get("revision") or "—",
                    "Owner": row["owner"],
                    "Status": row["status"],
                }
                for row in updates
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    labels = [f"{row['description']} · {row['owner']}" for row in updates]
    with st.form("design_review_form"):
        st.subheader("Update review status")
        selected = st.selectbox("Design update", range(len(labels)), format_func=lambda i: labels[i])
        decision = st.selectbox("Review decision", ["Under review", "Approved", "Needs changes"])
        submitted = st.form_submit_button("Save decision", type="primary")
    if submitted:
        updates[selected]["status"] = decision
        _notify(f"Design update {decision.lower()} · {updates[selected]['description']}")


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
    elif view == "Design & reviews":
        _design()
    elif view == "Procurement":
        _procurement()
    elif view == "Inspection & delivery":
        _inspection()
    elif view == "Finance":
        _finance()
