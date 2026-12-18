"""Demo project lifecycle views for Automate ProjectFlow."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime

import pandas as pd
import streamlit as st


_INITIAL_DATA = {
    "projects": [
        {
            "id": 1,
            "project": "Busbar Inspection System — Pilot",
            "saved": True,
            "customer": "Northstar Power",
            "stage": "Integration & testing",
            "progress": 64,
            "target_delivery": date(2027, 1, 22),
            "health": "On track",
        },
        {
            "id": 2,
            "project": "Switchgear thermal survey",
            "saved": True,
            "customer": "Metro Utilities",
            "stage": "Site inspection",
            "progress": 82,
            "target_delivery": date(2027, 1, 8),
            "health": "Needs attention",
        },
        {
            "id": 3,
            "project": "Substation monitoring upgrade",
            "saved": True,
            "customer": "Westline Energy",
            "stage": "Procurement",
            "progress": 38,
            "target_delivery": date(2027, 2, 15),
            "health": "On track",
        },
    ],
    "procurement": [
        {
            "item": "Industrial inspection camera",
            "supplier": "OptiVision Systems",
            "po": "PO-26041",
            "due": "18 Dec 2026",
            "value": 12800,
            "status": "In transit",
        },
        {
            "item": "Trolley chassis & wheel set",
            "supplier": "Precision Fabrication Co.",
            "po": "PO-26038",
            "due": "16 Dec 2026",
            "value": 6450,
            "status": "Overdue",
        },
        {
            "item": "Rugged field tablet",
            "supplier": "FieldTech Supply",
            "po": "PO-26043",
            "due": "21 Dec 2026",
            "value": 2100,
            "status": "Awaiting delivery",
        },
        {
            "item": "LED inspection lighting",
            "supplier": "Luma Industrial",
            "po": "PO-26044",
            "due": "23 Dec 2026",
            "value": 780,
            "status": "PO approved",
        },
    ],
    "transactions": [
        {
            "type": "Customer receipt",
            "party": "Northstar Power",
            "reference": "RCPT-1048 · Advance milestone",
            "date": "11 Dec 2026",
            "amount": 28000,
            "status": "Received",
        },
        {
            "type": "Supplier invoice",
            "party": "OptiVision Systems",
            "reference": "INV-OV-7821 · Camera",
            "date": "Due 28 Dec 2026",
            "amount": -12800,
            "status": "Awaiting goods receipt",
        },
        {
            "type": "Supplier invoice",
            "party": "Precision Fabrication Co.",
            "reference": "INV-PF-1904 · Trolley",
            "date": "Due 30 Dec 2026",
            "amount": -6450,
            "status": "Pending approval",
        },
        {
            "type": "Customer invoice",
            "party": "Northstar Power",
            "reference": "INV-AI-2026-093 · Design milestone",
            "date": "Due 05 Jan 2027",
            "amount": 14000,
            "status": "Submitted",
        },
    ],
    "findings": [],
    "design_updates": [],
    "approvals": [
        {"item": "Design change CR-003", "owner": "Technical lead", "status": "Pending"},
        {"item": "Site safety plan", "owner": "Authorized safety reviewer", "status": "Pending"},
        {"item": "Tablet purchase request", "owner": "Project manager", "status": "Pending"},
    ],
}

_WORKSTREAMS = [
    ("PO review & kickoff", "Scope, customer acceptance criteria, project owner", "Complete"),
    ("Requirements & trolley design", "Requirements reviewed, drawing and BOM released", "Complete"),
    ("Procurement & integration", "Camera, tablet, trolley assembly and checks", "In progress"),
    ("Verification & site inspection", "Test evidence, site release, inspection coverage", "Upcoming"),
    ("Delivery & customer acceptance", "Report, handover, sign-off and closeout", "Upcoming"),
]

_HEALTH_OPTIONS = ["On track", "Needs attention", "At risk"]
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


def _notify(message: str) -> None:
    st.session_state.projectflow_notice = message
    st.rerun()


def _money(amount: float) -> str:
    return f"USD {abs(amount):,.0f}"


def _delivery_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%d %b %Y").date()


def _project_header() -> None:
    st.caption("NORTHSTAR POWER  ·  CUSTOMER PO NSP-PO-8842  ·  PROJECT AI-2026-014")
    st.title("Busbar Inspection System — Pilot")
    st.write("Engineering, integration, and field inspection project")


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
            "saved": False,
        }
    )


def _draft_values(project_id: int) -> dict:
    """Current (possibly unsaved) values of a row's widgets."""
    get = lambda field: st.session_state.get(_field_key(project_id, field))
    return {
        "project": str(get("project") or "").strip(),
        "customer": str(get("customer") or "").strip(),
        "stage": get("stage"),
        "progress": get("progress"),
        "target_delivery": get("target_delivery"),
        "health": get("health"),
    }


def _save_project_row(project_id: int) -> None:
    row = next((r for r in _data()["projects"] if r["id"] == project_id), None)
    if row is None:
        return
    draft = _draft_values(project_id)
    missing = [label for label, field in (("project", "project"), ("customer", "customer")) if not draft[field]]
    if missing:
        st.session_state.projectflow_error = "Enter the " + " and ".join(missing) + " before saving."
        return
    row.update(draft)
    row["saved"] = True
    st.session_state.projectflow_notice = f"{row['project']} saved."


def _delete_project(project_id: int) -> None:
    projects = _data()["projects"]
    row = next((r for r in projects if r["id"] == project_id), None)
    if row is None:
        return
    projects.remove(row)
    st.session_state.projectflow_notice = f"{row['project'] or 'Blank project row'} deleted."


def _with_current(options: list, current) -> list:
    return options if current in options or current in (None, "") else [*options, current]


_ROW_WIDTHS = [3, 2.4, 2.2, 1.2, 1.7, 1.8, 1.6]


def _project_editor_rows() -> None:
    projects = _data()["projects"]
    saved = [r for r in projects if r["saved"]]
    project_names = sorted({r["project"] for r in saved if r["project"]})
    customers = sorted({r["customer"] for r in saved if r["customer"]})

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
        cols[2].selectbox(
            "Stage", _PROJECT_STAGES,
            index=_PROJECT_STAGES.index(row["stage"]) if row["stage"] in _PROJECT_STAGES else 0,
            key=_field_key(pid, "stage"), **common,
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

        stored = {k: row[k] for k in ("project", "customer", "stage", "progress", "health")}
        stored["target_delivery"] = _delivery_date(row["target_delivery"])
        dirty = not row["saved"] or _draft_values(pid) != stored
        with cols[6].container(horizontal=True, gap="small"):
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


def _project_status_table() -> None:
    rows = [
        {
            "Project": project["project"],
            "Customer": project["customer"],
            "Stage": project["stage"],
            "Progress": f"{project['progress']}%",
            "Target delivery": _delivery_date(project["target_delivery"]).strftime("%d %b %Y"),
            "Health": project["health"],
        }
        for project in _data()["projects"]
        if project["saved"]
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _procurement_table() -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Item": row["item"],
                    "Supplier": row["supplier"],
                    "Supplier PO": row["po"],
                    "Expected": row["due"],
                    "Value": _money(row["value"]),
                    "Received by": row.get("receiver", "—"),
                    "Status": row["status"],
                }
                for row in _data()["procurement"]
            ]
        ),
        hide_index=True,
        width="stretch",
    )


def _finance_table() -> None:
    rows = _data()["transactions"]
    st.dataframe(
        pd.DataFrame(
            [
                {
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


def _dashboard() -> None:
    st.caption(date.today().strftime("%A, %d %B %Y").upper())
    st.title("Project portfolio")
    st.write("Management overview of engineering work, procurement, delivery, and cash flow.")

    watch_items = sum(
        row["status"] in {"Overdue", "In transit", "Awaiting delivery"}
        for row in _data()["procurement"]
    )
    open_approvals = sum(row["status"] == "Pending" for row in _data()["approvals"])
    outstanding = sum(
        row["amount"]
        for row in _data()["transactions"]
        if row["type"] == "Customer invoice" and row["status"] not in {"Received", "Paid"}
    )

    metrics = st.columns(4)
    metrics[0].metric("Active projects", "08", "6 on track")
    metrics[1].metric("Open approvals", str(open_approvals), "Design & commercial")
    metrics[2].metric("Procurement watch", str(watch_items), "Overdue / delivery watch")
    metrics[3].metric("Customer invoices outstanding", _money(outstanding), "Across active projects")

    st.subheader("Project portfolio")
    _project_status_table()
    left, right = st.columns(2)
    with left:
        st.subheader("Needs attention")
        for message in (
            "Trolley chassis delivery is overdue — Precision Fabrication Co.",
            "Site safety plan approval is required before field work.",
            "Design milestone invoice follow-up is due 05 Jan 2027.",
        ):
            st.warning(message)
    with right:
        st.subheader("Busbar pilot — key figures")
        st.metric("Customer PO value", "USD 84,500")
        customer_receipts = sum(
            row["amount"]
            for row in _data()["transactions"]
            if row["type"] == "Customer receipt" and row["status"] == "Received"
        )
        supplier_commitments = sum(row["value"] for row in _data()["procurement"])
        st.metric("Customer receipts", _money(customer_receipts))
        st.metric("Supplier commitments", _money(supplier_commitments))
        st.progress(0.64, text="Project completion · 64%")

    st.subheader("Approvals awaiting action")
    pending = [row for row in _data()["approvals"] if row["status"] == "Pending"]
    if pending:
        st.dataframe(pd.DataFrame(pending), hide_index=True, width="stretch")
    else:
        st.success("No approvals are waiting.")

    st.subheader("Recent project activity")
    st.write("Design review approved · Camera mounting concept · 17 Dec 2026")
    st.write("Supplier PO issued · Industrial inspection camera · 17 Dec 2026")
    st.write("Customer advance received · Northstar Power · 11 Dec 2026")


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
    st.caption("Pick a value from each dropdown, or type a new project or customer name. "
               "Click the save icon to keep a row's changes. Changes are temporary to this demo session.")
    st.divider()
    _project_header()
    st.progress(0.64, text="Overall progress · 64%")
    metrics = st.columns(4)
    metrics[0].metric("Current stage", "Integration & testing")
    metrics[1].metric("Target handover", "22 Jan 2027")
    metrics[2].metric("Customer PO value", "USD 84,500")
    metrics[3].metric("Cost forecast", "USD 71,300")

    st.subheader("Stage gates")
    for index, (name, description, state) in enumerate(_WORKSTREAMS, start=1):
        if state == "Complete":
            st.success(f"{index}. {name} — {description}")
        elif state == "In progress":
            st.info(f"{index}. {name} — {description}")
        else:
            st.write(f"{index}. **{name}** — {description}")


def _design() -> None:
    st.title("Design & reviews")
    st.write("Control trolley requirements, design revisions, approvals, and build release.")
    left, right = st.columns(2)
    with left:
        st.subheader("Trolley design baseline")
        st.write("**Design owner:** Omar Rehman")
        st.write("**Current revision:** TR-04 · Rev C")
        st.write("**Design review:** Approved")
        st.write("**Bill of materials:** Released")
        st.write("**Next action:** Update cable routing drawing")
        st.subheader("Design checks")
        st.checkbox("Requirements linked to released design", value=True, disabled=True)
        st.checkbox("Independent review recorded", value=True, disabled=True)
        approval = next(
            (row for row in _data()["approvals"] if row["item"] == "Design change CR-003"),
            None,
        )
        if approval and approval["status"] == "Pending":
            with st.form("design_approval_form"):
                reviewer = st.text_input("Design reviewer")
                decision = st.selectbox("Review decision", ["Approved", "Needs changes"])
                submitted = st.form_submit_button("Record design decision", type="primary")
            if submitted:
                if not reviewer.strip():
                    st.error("Enter the design reviewer before recording a decision.")
                else:
                    approval["status"] = decision
                    approval["owner"] = reviewer.strip()
                    _notify(f"Design change CR-003 marked {decision.lower()}.")
        elif approval:
            st.write(f"**Design change CR-003:** {approval['status']} · {approval['owner']}")
    with right:
        st.subheader("Design milestones")
        st.success("Requirements and site constraints · 02 Dec")
        st.success("Trolley concept review approved · 10 Dec")
        st.info("Detailed design release · Rev C · In progress")
        st.write("Build and verification · Planned Jan 2027")

    with st.form("design_update_form"):
        st.subheader("Add a design update")
        description = st.text_input("Update or design change")
        owner = st.text_input("Owner", value="Omar Rehman")
        submitted = st.form_submit_button("Record update", type="primary")
    if submitted:
        if not description.strip():
            st.error("Enter a design update before recording it.")
        else:
            _data()["design_updates"].append(
                {"description": description.strip(), "owner": owner.strip(), "status": "Under review"}
            )
            _notify("Design update recorded for this demo session.")
    for update in reversed(_data()["design_updates"]):
        st.warning(f"{update['description']} · {update['owner']} · {update['status']}")


def _procurement() -> None:
    st.title("Procurement")
    st.write("Purchase requests, supplier orders, receipt checks, and invoice matching.")
    _procurement_table()

    options = _data()["procurement"]
    labels = [f"{row['po']} · {row['item']}" for row in options]
    with st.form("receipt_check_form"):
        st.subheader("Update purchase / receipt status")
        selected = st.selectbox("Purchase order", range(len(labels)), format_func=lambda i: labels[i])
        receipt_status = st.selectbox(
            "Status",
            ["PO approved", "In transit", "Received — inspection pending", "Received and inspected", "Overdue"],
        )
        receiver = st.text_input("Received / updated by")
        submitted = st.form_submit_button("Save status", type="primary")
    if submitted:
        row = options[selected]
        if receipt_status.startswith("Received") and not receiver.strip():
            st.error("Enter who received the goods. The receipt is marked incomplete until a receiver is recorded.")
        else:
            row["status"] = receipt_status
            row["receiver"] = receiver.strip()
            _notify(f"{row['po']} updated. Receiver: {receiver.strip() or 'Not applicable'}.")

    st.info("Before payment: verify the approved PO, received quantity and condition, and matching supplier invoice.")

    with st.form("purchase_request_form"):
        st.subheader("Demo purchase request")
        item = st.text_input("Item / service")
        supplier = st.text_input("Supplier (if known)")
        value = st.number_input("Estimated value (USD)", min_value=0.0, step=100.0)
        submitted = st.form_submit_button("Add request")
    if submitted:
        if not item.strip():
            st.error("Enter an item or service for the request.")
        else:
            options.append(
                {
                    "item": item.strip(),
                    "supplier": supplier.strip() or "Supplier to be confirmed",
                    "po": f"REQ-{len(options) + 1:04d}",
                    "due": "To be confirmed",
                    "value": value,
                    "status": "Request pending approval",
                }
            )
            _notify("Purchase request added to this demo session.")


def _inspection() -> None:
    st.title("Inspection & delivery")
    st.write("Record site readiness, busbar inspection coverage, evidence, and customer acceptance.")
    left, right = st.columns(2)
    with left:
        st.subheader("Site work release")
        st.write("Site survey: **Complete**")
        st.write("Safety plan approval: **Awaiting approval**")
        st.write("Camera calibration: **Scheduled**")
        st.write("Tablet inspection form: **Ready**")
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
        st.subheader("Inspection coverage")
        completed = min(len(_data()["findings"]), 24)
        st.metric("Locations recorded", f"{completed} / 24")
        st.progress(completed / 24, text=f"{round(completed / 24 * 100)}% coverage")
        st.write(f"Findings recorded: **{len(_data()['findings'])}**")
        st.write("Report status: **Not started**")

    if permit_ok and safety_ok and team_ok:
        st.success("Demo readiness checks are marked complete. Verify actual site authorization before real work.")
        with st.form("inspection_finding_form"):
            st.subheader("Record a busbar location")
            location = st.text_input("Busbar / location ID")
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
                _data()["findings"].append(
                    {
                        "location": location.strip(),
                        "inspector": inspector.strip(),
                        "result": result,
                        "evidence": evidence.strip(),
                        "notes": notes.strip(),
                    }
                )
                _notify("Inspection record added to this demo session.")
    else:
        st.error("Site work is blocked until every required readiness check is confirmed.")
    if _data()["findings"]:
        st.subheader("Recorded locations")
        st.dataframe(pd.DataFrame(_data()["findings"]), hide_index=True, width="stretch")

    st.subheader("Customer delivery checks")
    st.write("Design pack: **Complete** · Factory test report: **In progress**")
    st.write("Inspection report: **Not started** · Customer acceptance: **Not submitted**")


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

    with st.form("transaction_form"):
        st.subheader("Record a demo transaction")
        kind = st.selectbox("Transaction type", ["Customer receipt", "Customer invoice", "Supplier invoice", "Supplier payment"])
        party = st.text_input("Customer / supplier")
        reference = st.text_input("Invoice or payment reference")
        amount = st.number_input("Amount (USD)", min_value=0.0, step=100.0)
        status = st.selectbox("Status", ["Pending", "Submitted", "Received", "Approved", "Paid", "Awaiting goods receipt"])
        date = st.text_input("Date / due date", value="To be confirmed")
        submitted = st.form_submit_button("Record transaction", type="primary")
    if submitted:
        if not party.strip() or not reference.strip() or amount <= 0:
            st.error("Enter the party, reference, and a positive amount.")
        else:
            is_outgoing = kind in {"Supplier invoice", "Supplier payment"}
            _data()["transactions"].append(
                {
                    "type": kind,
                    "party": party.strip(),
                    "reference": reference.strip(),
                    "date": date.strip() or "To be confirmed",
                    "amount": -amount if is_outgoing else amount,
                    "status": status,
                }
            )
            _notify("Transaction recorded in this demo session; no payment was made.")

    st.caption("Demo tracking only—no bank, payment processor, or accounting system is connected.")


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
