"""Demo project lifecycle views for Automate ProjectFlow."""

from __future__ import annotations

import base64
import io
import json
import uuid
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import db
import users


_INITIAL_DATA = {
    "projects": [],
    "procurement": [],
    "transactions": [],
    "findings": [],
    "design_items": [],
    "boq": [],
    "expenses": [],
    "deliveries": [],
    "sourcing": [],
    "tasks": [],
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

_HEALTH_OPTIONS = ["On track", "Needs attention", "At risk", "Closed"]  # Closed: no bid, PO lost, finished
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
# Who brings in leads, and the engineers Sir can assign an inquiry to. Other names can be typed in.
_LEAD_SOURCES = ["Daud Muneer", "Aqsa Niaz", "Munawar", "Azeem"]
_ENGINEERS = ["Shehneen Fatima", "Zamna Rehman", "Sir Azeem", "Sir Munawar", "Mam Aqsa Niaz"]
# Why a proposal or PO was late, and why a PO was not awarded.
_NONE = "—"
_DELAY_REASONS = ["Internal approval", "Sourcing / vendor quotations", "Budget approval", "Technical issues / clarifications",
                  "Margin / pricing", "Client-side delay", "Other"]
# Our own decision not to quote (a no-bid), e.g. a tender whose service terms we can't meet.
_NO_BID_REASONS = ["Service terms too demanding (24/7, holidays, response time)", "Outside our scope / capability",
                   "Technical complexity", "Commercial / payment terms", "Penalties / liquidated damages",
                   "Not enough resources / capacity", "Deadline too short to prepare", "Low margin / not viable",
                   "Other"]
_BID_DECISIONS = ["Bidding", "No bid (declined)"]
_NO_BID = "No bid (declined)"
_FEEDBACK_TYPES = ["Still under evaluation", "Budget / approval awaited", "Technical clarification asked",
                   "Price negotiation", "Project postponed", "Awarded to competitor", "Project cancelled", "Other"]
_LOSS_REASONS = ["Price / margin too high", "Technical non-compliance", "Client budget cancelled / on hold",
                 "Lost to competitor", "Delivery time", "No response from client", "Other"]
_COMMENT_FIELDS = [
    ("project", "Project"),
    ("customer", "Customer"),
    ("nature", "Nature of inquiry"),
    ("stage", "Stage"),
    ("progress", "Progress"),
    ("bid_due", "Bid due date"),
    ("target_delivery", "Delivery date"),
    ("health", "Health"),
]
_COMMENT_LABELS = dict(_COMMENT_FIELDS)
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

_LIST_COLLECTIONS = ["projects", "procurement", "transactions", "findings", "design_items", "boq", "expenses", "deliveries",
                     "sourcing", "tasks", "activity"]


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


_OWNED_COLLECTIONS = ["projects", "design_items", "boq", "expenses", "deliveries", "sourcing", "tasks"]


def _stamp_new_rows(data: dict, snapshot: dict) -> None:
    """Remember who entered each new entry: only they (or an admin) may edit or delete it."""
    me = st.session_state.get("user")
    if not me:
        return
    for collection in _OWNED_COLLECTIONS:
        for row in data.get(collection, []):
            if not row.get("created_by") and (collection, str(row.get("id"))) not in snapshot:
                row["created_by"] = me


def _save_changes() -> None:
    data = st.session_state.get("projectflow_demo_data")
    if data is None:
        return
    snapshot = st.session_state.get("projectflow_snapshot", {})
    _stamp_new_rows(data, snapshot)
    rows = _record_rows(data)
    changed = {key: value for key, value in rows.items() if snapshot.get(key) != value}
    removed = set(snapshot) - set(rows)
    if changed or removed:
        db.save_rows(changed, removed)
    st.session_state.projectflow_snapshot = rows


_CLEANUP_MARK = ("meta", "test_data_cleared_2026_12")


def _clear_test_data(rows: list) -> list:
    """Once, before real data entry: keep only PepsiCo projects and their records; delete the rest.

    A marker row in the database makes sure this never runs again, so real entries are never touched.
    """
    if any((collection, key) == _CLEANUP_MARK for collection, key, _ in rows):
        return rows
    parsed = [(collection, key, json.loads(text)) for collection, key, text in rows]
    keep_ids = {str(value["id"]) for collection, _, value in parsed
                if collection == "projects" and "pepsi" in str(value.get("customer", "")).lower()}

    def keep(collection: str, key: str, value) -> bool:
        if collection == "projects":
            return key in keep_ids
        if collection == "lifecycle":
            return key in keep_ids
        if collection in ("design_items", "boq", "expenses", "deliveries", "sourcing"):
            return str(value.get("project_id")) in keep_ids
        return collection not in _LIST_COLLECTIONS  # old test entries: procurement, findings, activity log…

    kept, removed, files = [], set(), []
    for (collection, key, text), (_, _, value) in zip(rows, parsed):
        if keep(collection, key, value):
            kept.append((collection, key, text))
        else:
            removed.add((collection, key))
            files.extend(a["id"] for a in _iter_attachments(value) if a.get("id"))
    db.save_rows({_CLEANUP_MARK: json.dumps({"date": date.today().isoformat(), "kept": sorted(keep_ids)})}, removed)
    for attachment_id in files:  # free the space their uploaded files used
        try:
            db.delete_attachment(attachment_id)
        except Exception:
            pass
    return kept


def _load() -> None:
    data = deepcopy(_INITIAL_DATA)
    for collection, key, text in _clear_test_data(db.load_rows()):
        value = _from_json(json.loads(text))
        if collection == "lifecycle":
            data["lifecycle"][int(key)] = value
        elif collection in data:
            data[collection].append(value)
    st.session_state.projectflow_demo_data = data
    st.session_state.projectflow_snapshot = _record_rows(data)
    _merge_old_boq_approval(data)  # saved on the next sync
    _two_phase_layout(data)
    _rename_people(data)  # saved on the next sync
    _sourcing_layout(data)
    for row in data["projects"]:  # the PO stage of a lead is now called "Awaiting PO"
        if row.get("stage") == "Purchase order (PO)":
            row["stage"] = _AWAITING_PO


_RENAMED_PEOPLE = {"Aqsa Naz": "Aqsa Niaz", "Mam Aqsa Naz": "Mam Aqsa Niaz"}


def _rename_people(data: dict) -> None:
    """Names corrected after they were first used: fix them in saved projects and assignment history."""
    for row in data["projects"]:
        for field in ("lead_by", "assigned_to"):
            if row.get(field) in _RENAMED_PEOPLE:
                row[field] = _RENAMED_PEOPLE[row[field]]
        for entry in row.get("assignments") or []:
            if entry.get("engineer") in _RENAMED_PEOPLE:
                entry["engineer"] = _RENAMED_PEOPLE[entry["engineer"]]


def _sourcing_layout(data: dict) -> None:
    """Once per project: the Sourcing stage was added after BOQ. Leads already past it are not sent back."""
    later = ("drawings", "cost_sheet", "margin", "submission", "po")
    for row in data["projects"]:
        stages = data["lifecycle"].setdefault(row["id"], {})
        if stages.get("_layout", 0) >= 5:
            continue
        sourcing = stages.setdefault("sourcing", {})
        moved_on = (any(stages.get(k, {}).get("status") in _CLOSED for k in later)
                    or stages.get("po", {}).get("po_status") in ("Received", "Lost"))
        if moved_on and not sourcing.get("status"):
            sourcing["status"] = "Not applicable"
            sourcing["notes"] = "Sourcing stage added after this lead had moved past it."
        stages["_layout"] = 5  # stage / progress on the Leads page are left as they are


def _two_phase_layout(data: dict) -> None:
    """Once per project: fit stages saved before the tracker was split at the PO into the new layout."""
    for row in data["projects"]:
        stages = data["lifecycle"].setdefault(row["id"], {})
        if stages.get("_layout", 0) >= 4:
            continue
        if stages.get("_layout", 0) < 2:
            _split_at_po(row["id"], stages)
        if stages.get("_layout", 0) < 3:
            _merge_procurement_into_pr(stages)
        _merge_delivery_stages(stages)
        stages["_layout"] = 4
        _visits_started(row["id"])
        _sync_project_progress(row["id"])


def _merge_delivery_stages(stages: dict) -> None:
    """Delivery & testing and Handover & client acceptance became one stage."""
    old = stages.pop("delivery_testing", None)
    if not old:
        return
    handover = stages.setdefault("delivery", {})
    if handover.get("status", "Not started") == "Not started" and old.get("status"):
        handover["status"] = old["status"]
    for field in ("date", "person", "approved_by"):
        if old.get(field) and not handover.get(field):
            handover[field] = old[field]
    if old.get("notes"):
        handover["notes"] = "\n".join(n for n in (handover.get("notes", ""), f"Delivery & testing: {old['notes']}") if n)
    handover.setdefault("attachments", []).extend(old.get("attachments", []))


def _merge_procurement_into_pr(stages: dict) -> None:
    """Budget approval and Procurement became one stage: Purchase request (PR)."""
    old = stages.pop("procurement", None)
    if not old:
        return
    pr = stages.setdefault("budget", {})
    if pr.get("status", "Not started") == "Not started" and old.get("status"):
        pr["status"] = old["status"]
    if old.get("date") and not pr.get("date"):
        pr["date"] = old["date"]
    if old.get("approved_by") and not pr.get("person"):  # in the PR stage "Approved by" is the main person
        pr["person"] = old["approved_by"]
    if old.get("person") and not pr.get("requested_by"):
        pr["requested_by"] = old["person"]
    if old.get("notes"):
        pr["notes"] = "\n".join(n for n in (pr.get("notes", ""), f"Procurement: {old['notes']}") if n)
    pr.setdefault("attachments", []).extend(old.get("attachments", []))


def _split_at_po(project_id: int, stages: dict) -> None:
    """Stages saved before the tracker was split at the PO."""
    if stages:
        execution_started = any(stages.get(k, {}).get("status", "Not started") != "Not started"
                                for k in ("budget", "procurement", "site_visits", "delivery"))
        if execution_started and "detailed_design" not in stages:
            stages["detailed_design"] = {"status": "Not applicable",
                                         "notes": "Design was completed before the PO (set automatically)."}
        quote_started = any(stages.get(k, {}).get("status", "Not started") != "Not started"
                            for k in ("boq", "drawings", "cost_sheet", "margin", "submission", "po"))
        has_survey = any(_visit_phase(project_id, v) == "Before PO" for v in stages.get("site_visits", {}).get("visits", []))
        if quote_started and not has_survey and "site_survey" not in stages:
            stages["site_survey"] = {"status": "Not applicable",
                                     "notes": "No survey visit recorded before the PO (set automatically)."}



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
    """Saved leads the current user may see (admins: all)."""
    return [row for row in _data()["projects"] if row.get("saved") and _can_see_project(row)]


def _project_picker(label: str, key: str, current: str = "") -> str:
    names = _with_current([row["project"] for row in _saved_projects()], current if current != "—" else "")
    choice = st.selectbox(label, names, index=names.index(current) if current in names else None,
                          placeholder="Select a project (optional)", key=key)
    return choice or ""


def _money(amount: float) -> str:
    return f"PKR {abs(amount):,.0f}"


def _delivery_date(value: date | str | None) -> date | None:
    """Project delivery date (to the customer). Not the bid due date: that is the proposal deadline."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%d %b %Y").date()


def _bid_due(project_id: int) -> date | None:
    """Deadline to submit our proposal / bid: kept on the inquiry stage."""
    return _lifecycle(project_id).get("inquiry", {}).get("due_date")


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
            "lead_by": "",
            "assigned_to": "",
            "stage": _PROJECT_STAGES[0],
            "progress": 0,
            "target_delivery": None,  # set once the delivery date is known (usually from the PO)
            "health": _HEALTH_OPTIONS[0],
            "comments": {},
            "saved": False,
            "created_by": _me() or "",
        }
    )


_ROW_FIELDS = ["project", "customer", "nature", "lead_by", "assigned_to", "stage", "progress", "bid_due", "target_delivery", "health"]


def _editing() -> set:
    return st.session_state.setdefault("projectflow_editing", set())


def _clear_row_widgets(project_id: int) -> None:
    """Forget a row's edit widgets so the next edit starts from the saved values."""
    names = [*_ROW_FIELDS, *(f"comment_{field}" for field, _ in _COMMENT_FIELDS), "comment_new_field", "comment_new_text",
             "no_bid_reason", "no_bid_note"]
    for name in names:
        st.session_state.pop(_field_key(project_id, name), None)


def _start_edit(project_id: int) -> None:
    row = _project_row(project_id)
    if row is None or not _owns_project(row):
        st.session_state.projectflow_error = "Only the person who entered this lead, or an admin, can edit it."
        return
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
        "lead_by": str(get("lead_by") or "").strip(),
        "assigned_to": str(get("assigned_to") or "").strip(),
        "stage": str(get("stage") or "").strip(),
        "progress": get("progress"),
        "bid_due": get("bid_due"),
        "target_delivery": get("target_delivery"),
        "health": get("health"),
        "comments": {field: text for field, text in comments.items() if text},
    }


def _save_project_row(project_id: int) -> None:
    row = next((r for r in _data()["projects"] if r["id"] == project_id), None)
    if row is None or not _owns_project(row):
        return
    draft = _draft_values(project_id)
    missing = [field for field in ("project", "customer", "stage") if not draft[field]]
    if missing:
        st.session_state.projectflow_error = "Enter the " + ", ".join(missing) + " before saving."
        return
    engineer = draft.pop("assigned_to")
    _stage(project_id, "inquiry")["due_date"] = draft.pop("bid_due")
    row.update(draft)
    row["saved"] = True
    _assign(row, engineer)
    _save_bid_decision(row)
    _clear_row_widgets(project_id)
    _editing().discard(project_id)
    st.session_state.projectflow_notice = f"{row['project']} saved."
    _log(f"Project saved · {row['project']} · {row['customer']}")


def _save_bid_decision(row: dict) -> None:
    """Stage "No bid (declined)" on the Leads page = our decision not to quote, with its reason."""
    pid = row["id"]
    inquiry = _stage(pid, "inquiry")
    if row["stage"] == _NO_BID:
        inquiry["bid_decision"] = _NO_BID
        row["health"] = "Closed"
        for field in ("no_bid_reason", "no_bid_note"):
            value = st.session_state.get(_field_key(pid, field))
            if value is not None:
                inquiry[field] = value.strip() if isinstance(value, str) else value
        _log(f"No bid · {row['project']} · {_reason(inquiry.get('no_bid_reason')) or _NOT_RECORDED}")
    elif inquiry.get("bid_decision") == _NO_BID:  # decision reversed: back to the real stage
        inquiry["bid_decision"] = "Bidding"
        if row["health"] == "Closed":
            row["health"] = "On track"
        _sync_project_progress(pid)
    for field in ("no_bid_reason", "no_bid_note"):
        st.session_state.pop(_field_key(pid, field), None)


def _no_bid_inputs(row: dict) -> None:
    """Under a row being edited whose stage is set to No bid: why we are not quoting."""
    pid = row["id"]
    if st.session_state.get(_field_key(pid, "stage")) != _NO_BID:
        return
    inquiry = _lifecycle(pid).get("inquiry", {})
    with st.container(border=True):
        st.markdown(f":violet-badge[:material/do_not_disturb_on: {_NO_BID}] Why are we not quoting "
                    f"**{row['project'] or 'this lead'}**?")
        left, right = st.columns([1, 2])
        options = [_NONE, *_NO_BID_REASONS]
        left.selectbox("Reason", options, index=_index_of(options, inquiry.get("no_bid_reason"), 0),
                       key=_field_key(pid, "no_bid_reason"))
        right.text_area("Details", value=inquiry.get("no_bid_note", ""), height=90, key=_field_key(pid, "no_bid_note"),
                        placeholder="e.g. 1-year O&M contract: 24/7 call-outs incl. Sundays and Eid, 24 emergency "
                                    "shutdown visits + 4 preventive visits")
        st.caption("Click save on the row to keep this. The lead then counts under **Lost / no bid** on the Dashboard.")


def _current_user() -> str:
    return str(st.session_state.get("user") or "unknown user")


# ---------------------------------------------------------------------------
# Access: admins see and change everything. Employees see the leads they entered, sent or are the
# engineer on, and change only what they entered (older entries without an author: the lead's sender).
# ---------------------------------------------------------------------------

def _me() -> str | None:
    return st.session_state.get("user")


def _admin() -> bool:
    me = _me()
    return not me or users.is_admin(me)  # no login at all (local tools): full access


def _project_row(project_id) -> dict | None:
    return next((r for r in _data()["projects"] if r["id"] == project_id), None)


def _owns_project(row: dict) -> bool:
    if _admin():
        return True
    owner = row.get("created_by")
    return owner == _me() if owner else users.matches(row.get("lead_by"), _me())


def _can_see_project(row: dict) -> bool:
    if _admin():
        return True
    me = _me()
    return (row.get("created_by") == me or users.matches(row.get("lead_by"), me)
            or users.matches(row.get("assigned_to"), me) or _on_stage_team(row["id"], me))


def _stage_assignees(project_id, key: str) -> list[str]:
    """Logins assigned to one stage of a project (read-only: never creates records)."""
    return list(_data()["lifecycle"].get(project_id, {}).get(key, {}).get("assignees") or [])


def _on_stage_team(project_id, user: str | None) -> bool:
    stages = _data()["lifecycle"].get(project_id, {})
    return bool(user) and any(user in (rec.get("assignees") or []) for rec in stages.values() if isinstance(rec, dict))


def _is_team_lead(row: dict) -> bool:
    return users.matches(row.get("assigned_to"), _me())


def _can_assign(row: dict) -> bool:
    """Who may hand out the stages of a lead: admins, the person who entered it and its team lead."""
    return _admin() or _owns_project(row) or _is_team_lead(row)


def _can_edit_stage(project_id, key: str) -> bool:
    """A stage with assignees is edited by them (and by admins, the lead's owner and its team lead);
    a stage without assignees by anyone working on the lead."""
    row = _project_row(project_id)
    if row is None:
        return _admin()
    if _can_assign(row):
        return True
    assignees = _stage_assignees(project_id, key)
    return _me() in assignees if assignees else _can_see_project(row)


def _people_names() -> list[str]:
    """Full names of everyone who can log in, for the Team lead dropdown."""
    return [users.display_name(u) for u in users.people()]


def _can_change(entry: dict | None, project_id=None) -> bool:
    """May the current user edit or delete this entry (BOQ line, expense, visit, ...)?"""
    if _admin():
        return True
    owner = (entry or {}).get("created_by")
    if owner:
        return owner == _me()
    row = _project_row(project_id if project_id is not None else (entry or {}).get("project_id"))
    return bool(row) and _owns_project(row)


def _can_change_file(file: dict) -> bool:
    return _admin() or file.get("by") == _me()


def _owner_note(entry: dict) -> str:
    owner = entry.get("created_by")
    who = users.display_name(owner) if owner else "the person who entered it"
    return f"Entered by {who}. Only they or an admin can change it."


def _assign(row: dict, engineer: str) -> bool:
    """Assign (or unassign) an engineer, keeping who did it and when, for accountability."""
    engineer = (engineer or "").strip()
    if engineer == (row.get("assigned_to") or ""):
        return False
    by, today = _current_user(), date.today()
    row.update(assigned_to=engineer, assigned_by=by, assigned_on=today)
    row.setdefault("assignments", []).append({"engineer": engineer or _NOT_ASSIGNED, "by": by, "date": today})
    st.session_state.pop(_field_key(row["id"], "assigned_to"), None)  # Projects page shows the new value
    if engineer:
        _log(f"Assigned · {row['project']} → {engineer} · by {by}")
    else:
        _log(f"Unassigned · {row['project']} · by {by}")
    return True


def _assignment_note(row: dict) -> str:
    if not row.get("assigned_by"):
        return ""
    when = row.get("assigned_on")
    return f"Assigned by {row['assigned_by']}" + (f" on {when.strftime('%d %b %Y')}" if when else "")


def _delete_project(project_id: int) -> None:
    projects = _data()["projects"]
    row = next((r for r in projects if r["id"] == project_id), None)
    if row is None or not _owns_project(row):
        return
    projects.remove(row)
    for file in row.get("documents") or []:
        if file.get("id"):
            db.delete_attachment(file["id"])
    data = _data()
    data["lifecycle"].pop(project_id, None)
    data["design_items"] = [i for i in data["design_items"] if i["project_id"] != project_id]
    data["boq"] = [l for l in data["boq"] if l["project_id"] != project_id]
    data["expenses"] = [e for e in data["expenses"] if e.get("project_id") != project_id]
    data["deliveries"] = [d for d in data["deliveries"] if d.get("project_id") != project_id]
    data["sourcing"] = [l for l in data.get("sourcing", []) if l.get("project_id") != project_id]
    _editing().discard(project_id)
    st.session_state.projectflow_notice = f"{row['project'] or 'Blank project row'} deleted."
    if row.get("saved"):
        _log(f"Project deleted · {row['project']}")


def _index_of(options: list, current, default: int | None = 0) -> int | None:
    return options.index(current) if current in options else default


def _with_current(options: list, current) -> list:
    return options if current in options or current in (None, "") else [*options, current]


_ROW_WIDTHS = [1.75, 1.5, 1.55, 1.1, 1.35, 1.45, 0.95, 1.2, 1.2, 1.0, 3.1]
_HEALTH_BADGES = {"On track": "green", "Needs attention": "orange", "At risk": "red", "Closed": "gray"}


def _merged_options(base: list[str], extra) -> list[str]:
    """Base options first, then any extra values users have saved, without duplicates."""
    return list(dict.fromkeys([*base, *sorted(v for v in extra if v)]))


def _stored_values(row: dict) -> dict:
    stored = {k: row[k] for k in ("project", "customer", "stage", "progress", "health")}
    for field in ("nature", "lead_by", "assigned_to"):
        stored[field] = row.get(field, "")
    stored["bid_due"] = _bid_due(row["id"])
    stored["target_delivery"] = _delivery_date(row.get("target_delivery"))
    stored["comments"] = row.get("comments", {})
    return stored


def _comments_popover(row: dict, editing: bool) -> None:
    pid = row["id"]
    saved_comments = row.get("comments", {})
    labels = _COMMENT_LABELS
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


@st.dialog("Project documents", width="large")
def _documents_dialog(pid: int) -> None:
    row = next((r for r in _data()["projects"] if r["id"] == pid), None)
    if row is None:
        return
    st.markdown(f"**{row['project'] or 'New lead'}** · {row['customer'] or 'customer not chosen yet'}")
    st.caption("Tender / RFQ documents, client specifications, drawings, emails: anything that came with the lead.")
    _files_panel(row.setdefault("documents", []), f"project_{pid}_docs")


def _documents_button(row: dict) -> None:
    count = len(row.get("documents") or [])
    if st.button(str(count) if count else "", icon=":material/folder_open:", key=f"project_{row['id']}_docs",
                 help=f"Documents ({count}) · tender files, specs, drawings" if count else
                 "Upload documents · tender files, specs, drawings"):
        _documents_dialog(row["id"])


def _project_view_row(row: dict) -> None:
    pid = row["id"]
    cols = st.columns(_ROW_WIDTHS, vertical_alignment="center")
    cols[0].markdown(f"**{row['project']}**")
    cols[1].write(row["customer"])
    cols[2].write(row.get("nature") or "—")
    cols[3].write(row.get("lead_by") or "—")
    if row.get("assigned_to"):
        cols[4].markdown(f":blue-badge[:material/engineering: {row['assigned_to']}]",
                         help=_assignment_note(row) or None)
    else:
        cols[4].markdown(":orange-badge[Not assigned]")
    cols[5].write(row["stage"])
    cols[6].write(f"{row['progress']}%")
    due = _bid_due(pid)
    if due is None:
        cols[7].write("—")
    elif due < date.today() and _lead_status(pid) == "Preparing quote":
        cols[7].markdown(f":red[{due:%d %b %Y}]", help="Past the bid due date and not submitted yet")
    else:
        cols[7].write(due.strftime("%d %b %Y"))
    delivery = _delivery_date(row.get("target_delivery"))
    if row.get("stage") in (_PO_LOST, _NO_BID):
        cols[8].write("—")
    elif not _delivery_confirmed(row):
        cols[8].markdown(":gray-badge[Not confirmed]",
                         help=(f"Tentative: {delivery:%d %b %Y}. " if delivery else "")
                         + "The delivery date is confirmed once the PO is received.")
    elif delivery is None:
        cols[8].write("—")
    elif delivery < date.today() and _po_received(pid) and _stage_status(pid, "delivery") not in _CLOSED:
        cols[8].markdown(f":red[{delivery:%d %b %Y}]", help="Past the delivery date and not handed over yet")
    else:
        cols[8].write(delivery.strftime("%d %b %Y"))
    cols[9].markdown(f":{_HEALTH_BADGES.get(row['health'], 'gray')}-badge[{row['health']}]")
    with cols[10].container(horizontal=True, gap="small"):
        _comments_popover(row, editing=False)
        _documents_button(row)
        if _owns_project(row):
            st.button("", icon=":material/edit:", key=f"project_{pid}_edit", help="Edit this project",
                      on_click=_start_edit, args=(pid,))
            st.button("", icon=":material/delete:", key=f"project_{pid}_delete", help="Delete this project",
                      on_click=_delete_project, args=(pid,))
        else:
            st.button("", icon=":material/lock:", key=f"project_{pid}_locked", disabled=True,
                      help=_owner_note(row) if row.get("created_by") else
                      f"Sent by {row.get('lead_by') or 'someone else'}. Only they or an admin can edit it.")


def _project_edit_row(row: dict, project_names: list, customers: list, natures: list, stages: list,
                      senders: list, engineers: list) -> None:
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
    choice(cols[3], "Lead by", senders, row.get("lead_by", ""), "Who sent it", "lead_by")
    choice(cols[4], "Team lead", engineers, row.get("assigned_to", ""), "Team lead", "assigned_to")
    choice(cols[5], "Stage", stages, row["stage"], "Select or type a stage", "stage")
    progress_options = sorted(_with_current(_PROGRESS_OPTIONS, row["progress"]))
    cols[6].selectbox("Progress", progress_options, index=progress_options.index(row["progress"]),
                      format_func=lambda v: f"{v}%", key=_field_key(pid, "progress"), **common)
    cols[7].date_input("Bid due date", _bid_due(pid), format="DD/MM/YYYY", key=_field_key(pid, "bid_due"),
                       help="Deadline to submit our proposal / bid to the customer", **common)
    cols[8].date_input("Delivery date", _delivery_date(row.get("target_delivery")), format="DD/MM/YYYY",
                       key=_field_key(pid, "target_delivery"),
                       help="Date the project must be delivered to the customer, as per the PO. Before the PO "
                            "it shows as Not confirmed (any date entered is kept as tentative).", **common)
    cols[9].selectbox("Health", _HEALTH_OPTIONS,
                      index=_HEALTH_OPTIONS.index(row["health"]) if row["health"] in _HEALTH_OPTIONS else 0,
                      key=_field_key(pid, "health"), **common)
    with cols[10].container(horizontal=True, gap="small"):
        _comments_popover(row, editing=True)
        _documents_button(row)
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
    _no_bid_inputs(row)


def _project_editor_rows() -> None:
    me = _me()
    projects = [r for r in _data()["projects"]
                if (_can_see_project(r) if r["saved"] else r.get("created_by") in (None, "", me))]
    saved = [r for r in projects if r["saved"]]
    project_names = sorted({r["project"] for r in saved if r["project"]})
    customers = _merged_options(sorted(_PAKISTAN_CLIENTS), {r["customer"] for r in saved})
    natures = _merged_options(_INQUIRY_NATURE, {r.get("nature", "") for r in saved})
    stages = _merged_options(_PROJECT_STAGES, {r["stage"] for r in saved})
    senders = _merged_options(_LEAD_SOURCES, {r.get("lead_by", "") for r in saved})
    engineers = _merged_options(_people_names() or _ENGINEERS, {r.get("assigned_to", "") for r in saved})

    header = st.columns(_ROW_WIDTHS, vertical_alignment="bottom")
    labels = ["Project", "Customer", "Nature of inquiry", "Lead by", "Team lead", "Stage", "Progress",
              "Bid due date", "Delivery date", "Health", ""]
    for col, label in zip(header, labels):
        col.markdown(f"**{label}**")

    if not projects:
        st.info("No leads yet. Use **Add new lead** to create one.")
        return

    editing = _editing()
    for row in projects:
        if not row["saved"] or row["id"] in editing:
            _project_edit_row(row, project_names, customers, natures, stages, senders, engineers)
        else:
            _project_view_row(row)


def _comment_summary(comments: dict) -> str:
    labels = _COMMENT_LABELS
    return " · ".join(f"{labels.get(field, field)}: {text}" for field, text in comments.items() if text)


def _pending_approvals() -> list[dict]:
    names = {row["id"]: row["project"] for row in _data()["projects"]}
    pending = [
        {"Item": f"Design · {row['name']}", "Project": names.get(row["project_id"], "—"), "Status": row["status"]}
        for row in _data()["design_items"]
        if row["status"] == "Under review"
    ]
    return pending


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

# Chart colours (validated: the first three categorical slots pass every colour-blind check together).
_BAR = "#257de0"
_INK_2, _GRID, _AXIS = "#666666", "#e7e7e7", "#c2c2c2"
_HEALTH_LABEL = {"On track": "🟢 On track", "Needs attention": "🟠 Needs attention", "At risk": "🔴 At risk",
                 "Closed": "⚪ Closed"}
# Where a lead stands, in pipeline order. Lost is grey so the live statuses keep the colours.
_LEAD_STATUS = {"Preparing quote": "#257de0", "Quoted · awaiting PO": "#f47230", "Won (PO received)": "#00b894",
                "Lost": "#999999", _NO_BID: "#6a4ce2"}


def _style(chart):
    return (
        chart.configure(font="Source Sans Pro, system-ui, sans-serif")
        .configure_view(stroke=None)
        .configure_axis(labelColor=_INK_2, titleColor=_INK_2, gridColor=_GRID, domainColor=_AXIS,
                        tickColor=_AXIS, labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
        .configure_legend(labelColor=_INK_2, titleColor=_INK_2, title=None, labelFontSize=12, symbolType="square")
    )


def _past_submission(stage: str) -> bool:
    """A lead stage after proposal submission (Awaiting PO onward): the proposal has gone to the customer."""
    if stage not in _PROJECT_STAGES or stage in (_NO_BID,):
        return False
    return _PROJECT_STAGES.index(stage) > _PROJECT_STAGES.index(_STAGE_TITLES["submission"])


def _delivery_confirmed(row: dict) -> bool:
    """The delivery date is only firm once the PO is received; before that it is tentative at most."""
    if _po_received(row["id"]):
        return True
    stage = row.get("stage", "")
    return (stage in _PROJECT_STAGES and stage not in (_PO_LOST, _NO_BID)
            and _PROJECT_STAGES.index(stage) > _PROJECT_STAGES.index(_AWAITING_PO))


def _submitted(project_id: int) -> bool:
    record = _lifecycle(project_id).get("submission", {})
    row = next((r for r in _data()["projects"] if r["id"] == project_id), {})
    return (record.get("status") in _CLOSED or bool(record.get("date")) or bool(_quoted_cost(project_id))
            or _past_submission(row.get("stage", "")))


def _lead_status(project_id: int) -> str:
    if _declined(project_id):
        return _NO_BID
    po = _po_status(project_id)
    if po == "Lost":
        return "Lost"
    if po == "Received":
        return "Won (PO received)"
    return "Quoted · awaiting PO" if _submitted(project_id) else "Preparing quote"


_NOT_ASSIGNED = "Not assigned"


def _reason(value) -> str | None:
    return value if value and value != _NONE else None


def _leads_frame(projects: list[dict]) -> pd.DataFrame:
    rows = []
    today = date.today()
    for p in projects:
        pid = p["id"]
        inquiry = _lifecycle(pid).get("inquiry", {})
        submission = _lifecycle(pid).get("submission", {})
        due = inquiry.get("due_date")
        status = _lead_status(pid)
        rows.append({
            "id": pid, "Reference": inquiry.get("reference") or "—", "Project": p["project"],
            "Customer": p["customer"], "Nature": p.get("nature") or "—",
            "Lead by": p.get("lead_by") or "—", "Engineer": p.get("assigned_to") or _NOT_ASSIGNED,
            "Received": inquiry.get("date"), "Via": inquiry.get("channel") or "—",
            "Contact": inquiry.get("source") or "—", "Status": status, "Stage": p["stage"],
            "Health": p["health"], "Proposal due": due,
            "Days to due": (due - today).days if due and status == "Preparing quote" else None,
            "Submitted on": submission.get("date"),
            "Follow-up by": _lifecycle(pid).get("po", {}).get("person") or "—",
            "PO status": _po_status(pid),
            "Proposal delay": _reason(submission.get("delay_reason")),
            "PO delay": _reason(_lifecycle(pid).get("po", {}).get("delay_reason")),
            "Lost reason": _reason(_lifecycle(pid).get("po", {}).get("loss_reason")),
            "No-bid reason": _reason(inquiry.get("no_bid_reason")),
            "Delay days": _schedule_delay(pid)[0], "Late stage": _schedule_delay(pid)[1],
            "Feedback": _reason(_lifecycle(pid).get("po", {}).get("feedback_type")),
            "Next follow-up": _lifecycle(pid).get("po", {}).get("next_follow_up"),
            "Margin %": float(_lifecycle(pid).get("margin", {}).get("margin_pct") or 0) or None,
        })
    return pd.DataFrame(rows)


def _dashboard_filters(frame: pd.DataFrame) -> pd.DataFrame:
    active = sum(bool(st.session_state.get(k)) for k in
                 ("dash_customer", "dash_nature", "dash_lead_by", "dash_engineer", "dash_health"))
    with st.popover(f"Filters ({active})" if active else "Filters", icon=":material/filter_list:",
                    type="primary" if active else "secondary"):
        # The same lists as the Projects page: every known client / nature, plus any typed in by users.
        customer_options = _merged_options(sorted(_PAKISTAN_CLIENTS), set(frame["Customer"]))
        nature_options = _merged_options(_INQUIRY_NATURE, set(frame["Nature"]) - {"—"})
        sender_options = _merged_options(_LEAD_SOURCES, set(frame["Lead by"]) - {"—"})
        engineer_options = [*_merged_options(_ENGINEERS, set(frame["Engineer"]) - {_NOT_ASSIGNED}), _NOT_ASSIGNED]
        customers = st.multiselect("Customer", customer_options, placeholder="All customers",
                                   key="dash_customer")
        natures = st.multiselect("Nature of inquiry", nature_options, placeholder="All types",
                                 key="dash_nature")
        senders = st.multiselect("Lead by", sender_options, placeholder="Everyone", key="dash_lead_by")
        engineers = st.multiselect("Assigned engineer", engineer_options, placeholder="All engineers",
                                   key="dash_engineer")
        health = st.pills("Health", _HEALTH_OPTIONS, selection_mode="multi", key="dash_health",
                          format_func=lambda h: _HEALTH_LABEL.get(h, h))
    if customers:
        frame = frame[frame["Customer"].isin(customers)]
    if natures:
        frame = frame[frame["Nature"].isin(natures)]
    if senders:
        frame = frame[frame["Lead by"].isin(senders)]
    if engineers:
        frame = frame[frame["Engineer"].isin(engineers)]
    if health:
        frame = frame[frame["Health"].isin(health)]
    return frame


def _priority(days) -> str:
    if days is None or pd.isna(days):
        return "—"
    days = int(days)
    if days < 0:
        return f"🔴 Overdue {-days} d"
    when = "today" if days == 0 else f"{days} d left"
    return f"🔴 {when}" if days <= 3 else f"🟠 {when}" if days <= 7 else f"🟢 {when}"


_LEAD_COLUMNS = {
    "Project": st.column_config.TextColumn("Project", width=140),
    "Customer": st.column_config.TextColumn("Customer", width=110),
    "Received": st.column_config.DateColumn("Received", format="DD MMM YYYY", width=90),
    "Proposal due": st.column_config.DateColumn("Due", format="DD MMM YYYY", width=90),
    "Submitted on": st.column_config.DateColumn("Submitted", format="DD MMM YYYY", width=90),
    "Priority": st.column_config.TextColumn("Priority", width=105),
    "Days waiting": st.column_config.NumberColumn("Waiting", format="%d days", width=80),
}


@st.dialog("Inquiries", width="large")
def _lead_list(title: str, ids: list) -> None:
    frame = st.session_state.get("projectflow_lead_frame")
    st.markdown(f"**{title}** · {len(ids)}")
    if frame is None or not ids:
        st.caption("No inquiries here right now.")
        return
    columns = ["Reference", "Project", "Customer", "Lead by", "Engineer", "Received", "Status", "Stage", "Proposal due"]
    rows = frame[frame["id"].isin(ids)]
    if rows["Status"].isin(["Lost", _NO_BID]).any():  # lost / declined: show why, instead of the stage
        columns = [*columns[:6], "Status", "Submitted on", "Reason"]
    reason = rows["Lost reason"].where(rows["Status"] == "Lost", rows["No-bid reason"])
    shown = rows.assign(Reason=reason.fillna(_NOT_RECORDED)).set_index("id")[columns]
    engineers = [*_merged_options(_ENGINEERS, set(shown["Engineer"]) - {_NOT_ASSIGNED}), _NOT_ASSIGNED]
    edited = st.data_editor(
        shown, hide_index=True, width="stretch", key=f"lead_list_{title}",
        disabled=[c for c in columns if c != "Engineer"],
        column_config={**_LEAD_COLUMNS, "Engineer": st.column_config.SelectboxColumn(
            "Engineer ✎", options=engineers, required=True, help="Click a cell to assign an engineer")},
    )
    changed = [pid for pid in shown.index if edited.at[pid, "Engineer"] != shown.at[pid, "Engineer"]]
    samples = [pid for pid in changed if pid < 0]
    if samples:
        st.caption(f":orange[:material/info:] {len(samples)} change(s) are on sample (demo) inquiries — "
                   "those are not saved.")
    real = [pid for pid in changed if pid > 0]
    st.caption(f"Assignments are saved as made by **{_current_user()}** on {date.today():%d %b %Y}.")
    if st.button(f"Save assignments ({len(real)})" if real else "Save assignments", type="primary",
                 icon=":material/save:", disabled=not real, key=f"lead_list_save_{title}"):
        projects = {r["id"]: r for r in _saved_projects()}
        names = []
        for pid in real:
            engineer = edited.at[pid, "Engineer"]
            row = projects.get(int(pid))
            if row and _assign(row, "" if engineer == _NOT_ASSIGNED else engineer):
                names.append(f"{row['project']} → {engineer}")
        if names:
            st.session_state.projectflow_notice = "Assigned: " + "; ".join(names)
            _save_changes()
        st.rerun()


def _lead_tiles(frame: pd.DataFrame) -> None:
    today = date.today()
    preparing = frame[frame["Status"] == "Preparing quote"]
    days = preparing["Days to due"]
    received = frame["Received"].map(lambda d: bool(d) and not pd.isna(d) and (d.year, d.month) == (today.year, today.month))
    won = frame[frame["Status"] == "Won (PO received)"]
    quoted = frame[~frame["Status"].isin(["Preparing quote", _NO_BID])]
    win_rate = f"Win rate {len(won) / len(quoted) * 100:.0f}% of quoted" if len(quoted) else "No quotes yet"
    tiles = [
        ("Open", "Inquiries still being quoted", ":material/inbox:", "blue", preparing),
        ("This month", f"Inquiries received in {today.strftime('%B')}", ":material/mark_email_unread:", "violet",
         frame[received]),
        ("Due in 7 days", "Proposals to submit", ":material/schedule:", "orange", preparing[(days >= 0) & (days <= 7)]),
        ("Overdue", "Proposals past due", ":material/error:", "red", preparing[days < 0]),
        ("Awaiting PO", "Quoted to customer", ":material/hourglass_top:", "gray",
         frame[frame["Status"] == "Quoted · awaiting PO"]),
        ("POs won", win_rate, ":material/workspace_premium:", "green", won),
        ("Lost / no bid", "POs not awarded, or inquiries we declined to quote", ":material/cancel:", "gray",
         frame[frame["Status"].isin(["Lost", _NO_BID])]),
    ]
    cols = st.columns(len(tiles), border=True, gap="small")
    for col, (label, note, icon, color, rows) in zip(cols, tiles):
        with col:
            with st.container(horizontal=True, vertical_alignment="center", gap="xsmall"):
                st.markdown(f"**{label}**", width="stretch")
                if st.button("", icon=":material/arrow_forward:", type="tertiary", help=f"View all · {note}",
                             key=f"dash_tile_{label}", width="content"):
                    _lead_list(f"{label} · {note}", list(rows["id"]))
            st.markdown(f"### :{color}-background[:{color}[{icon}]]&nbsp;&nbsp;{len(rows)}")


def _status_donut(frame: pd.DataFrame):
    counts = frame["Status"].value_counts()
    total = int(counts.sum())
    data = pd.DataFrame({"Status": list(_LEAD_STATUS), "Inquiries": [int(counts.get(s, 0)) for s in _LEAD_STATUS]})
    short = {"Preparing quote": "Preparing", "Quoted · awaiting PO": "Awaiting", "Won (PO received)": "Won",
             "Lost": "Lost", _NO_BID: "No bid"}
    data["Label"] = [f"{short[s]} {n} · {n / total * 100:.0f}%" for s, n in zip(data["Status"], data["Inquiries"])]
    pick = alt.selection_point(fields=["Status"], name="status")
    arc = alt.Chart(data).mark_arc(innerRadius=40, outerRadius=62, stroke="white", strokeWidth=2).encode(
        theta=alt.Theta("Inquiries:Q", stack=True),
        color=alt.Color("Label:N", sort=list(data["Label"]),
                        scale=alt.Scale(domain=list(data["Label"]), range=list(_LEAD_STATUS.values())),
                        legend=alt.Legend(orient="bottom", columns=3, labelLimit=110, columnPadding=6, labelFontSize=10,
                                          symbolSize=60, rowPadding=2)),
        opacity=alt.condition(pick, alt.value(1), alt.value(0.35)),
        order=alt.Order("order:Q"),
        tooltip=[alt.Tooltip("Status:N"), alt.Tooltip("Inquiries:Q")],
    ).transform_calculate(order=f"indexof({list(_LEAD_STATUS)}, datum.Status)").add_params(pick)
    caption = alt.Chart(pd.DataFrame({"t": ["Total"]})).mark_text(dy=-12, fontSize=12, color=_INK_2).encode(text="t:N")
    number = alt.Chart(pd.DataFrame({"t": [str(total)]})).mark_text(dy=10, fontSize=24, fontWeight="bold",
                                                                    color="#31333f").encode(text="t:N")
    return _style((arc + caption + number).properties(height=225))


def _nature_chart(frame: pd.DataFrame):
    data = frame["Nature"].value_counts().rename_axis("Nature").reset_index(name="Inquiries")
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=11, color=_BAR).encode(
        y=alt.Y("Nature:N", sort="-x", title=None, axis=alt.Axis(labelLimit=150, labelFontSize=11, labelOverlap=False)),
        x=alt.X("Inquiries:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        tooltip=[alt.Tooltip("Nature:N"), alt.Tooltip("Inquiries:Q")],
    )
    labels = bars.mark_text(align="left", dx=6, color=_INK_2, fontSize=12).encode(text="Inquiries:Q")
    return _style((bars + labels).properties(height=alt.Step(18)))


def _monthly_chart(frame: pd.DataFrame):
    this_month = pd.Timestamp(date.today()).to_period("M")
    months = [this_month - i for i in range(5, -1, -1)]
    dated = [pd.Timestamp(d).to_period("M") for d in frame["Received"] if d and not pd.isna(d)]
    data = pd.DataFrame({"Month": [m.to_timestamp() for m in months], "Inquiries": [dated.count(m) for m in months]})
    bars = alt.Chart(data).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.6},
                                    color=_BAR).encode(
        x=alt.X("yearmonth(Month):O", title=None, axis=alt.Axis(labelAngle=0, format="%b")),
        y=alt.Y("Inquiries:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        tooltip=[alt.Tooltip("yearmonth(Month):T", title="Month", format="%B %Y"), alt.Tooltip("Inquiries:Q")],
    )
    labels = bars.mark_text(dy=-8, color=_INK_2, fontSize=12).encode(text="Inquiries:Q")
    return _style((bars + labels).properties(height=190))


def _assign_panel() -> None:
    """Assign an engineer right on the dashboard; who assigned it and when is saved with the project."""
    projects = _saved_projects()
    unassigned = sum(not r.get("assigned_to") for r in projects)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("**Resource Allocation**", width="stretch")
        if unassigned:
            st.markdown(f":orange-badge[{unassigned} pending allocation]", width="content")
    if not projects:
        st.caption("No saved projects yet. Sample (demo) inquiries can't be assigned — add real ones on **Leads**.")
        return
    # Unassigned first, newest first within each group.
    projects = sorted(projects, key=lambda r: (bool(r.get("assigned_to")), -r["id"]))
    labels = {r["id"]: f"{r['project']} · {r['customer']}" + ("" if r.get("assigned_to") else "  (not assigned)")
              for r in projects}
    pid = st.selectbox("Project", list(labels), format_func=labels.get, key="assign_project")
    row = next(r for r in projects if r["id"] == pid)
    engineers = _merged_options(_ENGINEERS, {r.get("assigned_to", "") for r in projects})
    engineer = st.selectbox("Engineer", engineers, index=_index_of(engineers, row.get("assigned_to"), None),
                            placeholder="Choose an engineer", accept_new_options=True, key=f"assign_engineer_{pid}")
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        if st.button("Save", type="primary", icon=":material/save:", key="assign_save",
                     disabled=not engineer or engineer == row.get("assigned_to"),
                     help=f"Saved as assigned by {_current_user()} on {date.today():%d %b %Y}"):
            if _assign(row, engineer):
                st.session_state.projectflow_notice = f"{row['project']} assigned to {engineer}."
                _save_changes()
            st.rerun()
        if row.get("assigned_to") and st.button("", icon=":material/person_remove:", key="assign_remove",
                                                help="Remove this assignment"):
            _assign(row, "")
            st.session_state.projectflow_notice = f"{row['project']} is no longer assigned."
            _save_changes()
            st.rerun()
        history = row.get("assignments", [])
        with st.popover("", icon=":material/history:", help="Assignment history", key="assign_history"):
            if row.get("assigned_to"):
                st.caption(f"Now: **{row['assigned_to']}** · "
                           f"{_assignment_note(row) or 'assigned before history was kept'}")
            for h in reversed(history):
                st.markdown(f"- {h['date']:%d %b %Y} · **{h['engineer']}** · by {h['by']}")
            if not history and not row.get("assigned_to"):
                st.caption("Not assigned yet.")


def _people_chart(frame: pd.DataFrame, field: str, base: list):
    """Inquiries per person, split by lead status (same colours as the Lead status donut)."""
    people = _merged_options(base, set(frame[field]) - {"—", _NOT_ASSIGNED})
    if field == "Engineer" and (frame[field] == _NOT_ASSIGNED).any():
        people.append(_NOT_ASSIGNED)
    counts = frame.groupby([field, "Status"]).size()
    data = pd.DataFrame([{"Person": person, "Status": status, "Inquiries": int(counts.get((person, status), 0))}
                         for person in people for status in _LEAD_STATUS])
    data["order"] = data["Status"].map(list(_LEAD_STATUS).index)
    totals = data.groupby("Person", as_index=False)["Inquiries"].sum()
    bars = alt.Chart(data).mark_bar(height=16, stroke="white", strokeWidth=2).encode(
        y=alt.Y("Person:N", sort=people, title=None, axis=alt.Axis(labelLimit=160)),
        x=alt.X("sum(Inquiries):Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("Status:N", scale=alt.Scale(domain=list(_LEAD_STATUS), range=list(_LEAD_STATUS.values())),
                        legend=None),
        order=alt.Order("order:Q"),
        tooltip=[alt.Tooltip("Person:N", title=field), alt.Tooltip("Status:N"), alt.Tooltip("Inquiries:Q")],
    )
    labels = alt.Chart(totals).mark_text(align="left", dx=6, color=_INK_2, fontSize=12).encode(
        y=alt.Y("Person:N", sort=people), x="Inquiries:Q", text="Inquiries:Q")
    return _style((bars + labels).properties(height=alt.Step(28)))


_DELAY_SERIES = {"Proposal late": "#257de0", "PO late": "#f47230"}
_NOT_RECORDED = "Reason not recorded"


def _late(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Late proposals (submitted after the due date, or still open past it) and POs waiting 30+ days."""
    today = date.today()
    proposal = frame.apply(lambda r: bool(r["Proposal due"]) and not pd.isna(r["Proposal due"]) and (
        (r["Submitted on"] is not None and not pd.isna(r["Submitted on"]) and r["Submitted on"] > r["Proposal due"])
        or (r["Status"] == "Preparing quote" and r["Proposal due"] < today)), axis=1)
    po = frame.apply(lambda r: r["Status"] == "Quoted · awaiting PO" and r["Submitted on"] is not None
                     and not pd.isna(r["Submitted on"]) and (today - r["Submitted on"]).days > 30, axis=1)
    return proposal, po


def _delay_chart(frame: pd.DataFrame):
    late_proposal, late_po = _late(frame)
    rows = []
    for stage, column, late in (("Proposal late", "Proposal delay", late_proposal), ("PO late", "PO delay", late_po)):
        for reason, is_late in zip(frame[column], late):
            if reason and not pd.isna(reason):
                rows.append({"Reason": reason, "Delayed": stage})
            elif is_late:
                rows.append({"Reason": _NOT_RECORDED, "Delayed": stage})
    if not rows:
        return None
    data = pd.DataFrame(rows).groupby(["Reason", "Delayed"], as_index=False).size().rename(columns={"size": "Count"})
    order = [*[x for x in _DELAY_REASONS if x in set(data["Reason"])], *([_NOT_RECORDED] if _NOT_RECORDED in set(data["Reason"]) else [])]
    bars = alt.Chart(data).mark_bar(height=13, stroke="white", strokeWidth=2).encode(
        y=alt.Y("Reason:N", sort=order, title=None, axis=alt.Axis(labelLimit=170, labelFontSize=11, labelOverlap=False)),
        x=alt.X("sum(Count):Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("Delayed:N", scale=alt.Scale(domain=list(_DELAY_SERIES), range=list(_DELAY_SERIES.values())),
                        legend=alt.Legend(orient="top", direction="horizontal", labelFontSize=11, symbolSize=60)),
        tooltip=[alt.Tooltip("Reason:N"), alt.Tooltip("Delayed:N"), alt.Tooltip("Count:Q")],
    )
    totals = data.groupby("Reason", as_index=False)["Count"].sum()
    labels = alt.Chart(totals).mark_text(align="left", dx=5, color=_INK_2, fontSize=11).encode(
        y=alt.Y("Reason:N", sort=order), x="Count:Q", text="Count:Q")
    return _style((bars + labels).properties(height=alt.Step(19)))


def _loss_chart(frame: pd.DataFrame):
    lost = frame[frame["Status"] == "Lost"]
    if lost.empty:
        return None
    data = lost["Lost reason"].fillna(_NOT_RECORDED).value_counts().rename_axis("Reason").reset_index(name="POs lost")
    # Each reason keeps its own colour (fixed order); "not recorded" stays grey.
    reasons = [*_LOSS_REASONS, _NOT_RECORDED]
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=14).encode(
        y=alt.Y("Reason:N", sort=list(data["Reason"]), title=None, axis=alt.Axis(labelLimit=170, labelFontSize=11)),
        x=alt.X("POs lost:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("Reason:N", scale=alt.Scale(domain=reasons, range=[*_CATEGORICAL[:len(_LOSS_REASONS)], "#999999"]),
                        legend=None),
        tooltip=[alt.Tooltip("Reason:N"), alt.Tooltip("POs lost:Q")],
    )
    labels = bars.mark_text(align="left", dx=5, fontSize=11).encode(text="POs lost:Q", color=alt.value(_INK_2))
    return _style((bars + labels).properties(height=alt.Step(22)))


def _no_bid_chart(frame: pd.DataFrame):
    declined = frame[frame["Status"] == _NO_BID]
    if declined.empty:
        return None
    data = declined["No-bid reason"].fillna(_NOT_RECORDED).value_counts().rename_axis("Reason").reset_index(name="Declined")
    reasons = [*_NO_BID_REASONS[:8], _NOT_RECORDED]
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=14).encode(
        y=alt.Y("Reason:N", sort=list(data["Reason"]), title=None, axis=alt.Axis(labelLimit=190, labelFontSize=11)),
        x=alt.X("Declined:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("Reason:N", scale=alt.Scale(domain=reasons, range=[*_CATEGORICAL, "#999999"]), legend=None),
        tooltip=[alt.Tooltip("Reason:N"), alt.Tooltip("Declined:Q")],
    )
    labels = bars.mark_text(align="left", dx=5, fontSize=11).encode(text="Declined:Q", color=alt.value(_INK_2))
    return _style((bars + labels).properties(height=alt.Step(22)))


# Validated categorical palette (fixed order). A client keeps its colour whatever the filters show.
_CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def _won_margins(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[(frame["Status"] == "Won (PO received)") & frame["Margin %"].notna()]


def _margin_clients(frame: pd.DataFrame) -> list[str]:
    """The (at most 8) clients with the most won POs, alphabetically: the colour order."""
    won = _won_margins(frame)["Customer"].value_counts()
    return sorted(won.index[:len(_CATEGORICAL)])


def _margin_chart(frame: pd.DataFrame, clients: list[str]):
    won = _won_margins(frame)
    won = won[won["Customer"].isin(clients)]
    if won.empty:
        return None, None
    data = won.groupby("Customer", as_index=False).agg(**{"Average margin": ("Margin %", "mean"),
                                                          "Won": ("Margin %", "size")})
    data["Label"] = data["Average margin"].map(lambda m: f"{m:.0f}%")
    order = list(data.sort_values("Average margin", ascending=False)["Customer"])
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=14).encode(
        y=alt.Y("Customer:N", sort=order, title=None, axis=alt.Axis(labelLimit=150, labelFontSize=11)),
        x=alt.X("Average margin:Q", title=None, axis=alt.Axis(format="d", labelExpr="datum.value + '%'")),
        color=alt.Color("Customer:N", scale=alt.Scale(domain=clients, range=_CATEGORICAL[:len(clients)]), legend=None),
        tooltip=[alt.Tooltip("Customer:N"), alt.Tooltip("Average margin:Q", format=".1f", title="Avg winning margin %"),
                 alt.Tooltip("Won:Q", title="POs won")],
    )
    labels = alt.Chart(data).mark_text(align="left", dx=5, color=_INK_2, fontSize=11).encode(
        y=alt.Y("Customer:N", sort=order),
        x="Average margin:Q", text="Label:N")
    overall = won["Margin %"].mean()
    return _style((bars + labels).properties(height=alt.Step(22))), overall


def _selected(event, name: str, field: str) -> str | None:
    try:
        points = event.selection[name]
        return points[0][field] if points else None
    except (AttributeError, KeyError, IndexError, TypeError):
        return None


def _by_received(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.assign(_d=frame["Received"].map(lambda d: d if d and not pd.isna(d) else date.min)).sort_values(
        "_d", ascending=False).drop(columns="_d")


def _customer_overview(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for customer, group in frame.groupby("Customer"):
        quoted = int((group["Status"] != "Preparing quote").sum())
        won = int((group["Status"] == "Won (PO received)").sum())
        rows.append({"Customer": customer, "Inquiries": len(group), "Quoted": quoted, "Won": won,
                     "Lost": int((group["Status"] == "Lost").sum()),
                     "Win rate": round(won / quoted * 100) if quoted else None})
    return pd.DataFrame(rows).sort_values(["Inquiries", "Won"], ascending=False)


_DEMO_JOBS = [
    ("Boiler PLC upgrade", "Automation / PLC-SCADA"), ("MCC panel replacement", "Electrical panels"),
    ("SCADA retrofit", "Retrofit / upgrade"), ("Bus bar thermography", "Inspection & testing"),
    ("Packing line automation", "Turnkey project (design, supply, install, commission)"),
    ("VFD supply", "Supply only"), ("LT panel supply & install", "Supply & installation"),
    ("Substation design", "Design & engineering"), ("Annual maintenance contract", "Maintenance / AMC"),
    ("Compressor trip troubleshooting", "Service call / troubleshooting"), ("Energy audit", "Consultancy"),
    ("PLC spare parts", "Spare parts"), ("Power factor correction panel", "Electrical panels"),
    ("Water treatment automation", "Automation / PLC-SCADA"), ("Earthing system testing", "Inspection & testing"),
]
_DEMO_CUSTOMERS = ["PepsiCo Pakistan", "Nestlé Pakistan", "Lucky Cement", "Engro Fertilizers", "K-Electric",
                   "Fauji Fertilizer Company (FFC)", "Interloop", "Honda Atlas Cars", "OGDCL", "Getz Pharma",
                   "Unilever Pakistan", "Maple Leaf Cement", "Packages Limited", "Attock Refinery"]


def _demo_leads() -> pd.DataFrame:
    """Sample inquiries for presenting the dashboard. Built in memory only: never saved, and never shown on
    Projects or the Project Tracker. Negative ids keep them apart from real projects."""
    import random
    rng = random.Random(2026)
    today = date.today()
    phase_1 = [_STAGE_TITLES[k] for k in ("architecture", "boq", "drawings", "cost_sheet", "margin")]
    phase_2 = [_STAGE_TITLES[k] for k in _PHASE_2]
    rows = []
    for n in range(1, 41):
        age = int(rng.triangular(0, 180, 20))  # more inquiries in recent months
        received = date.fromordinal(today.toordinal() - age)
        name, nature = rng.choice(_DEMO_JOBS)
        roll = rng.random()
        if age < 25 or (age < 45 and roll < 0.4):
            status = "Preparing quote"
        elif roll < 0.45:
            status = "Quoted · awaiting PO"
        elif roll < 0.87:
            status = "Won (PO received)"
        else:
            status = "Lost" if n % 2 else _NO_BID
        due = date.fromordinal(received.toordinal() + rng.randint(10, 30))
        submitted = date.fromordinal(received.toordinal() + rng.randint(7, 20)) if status != "Preparing quote" else None
        submitted = None if status == _NO_BID else submitted
        stage = (rng.choice(phase_1) if status == "Preparing quote" else _AWAITING_PO
                 if status == "Quoted · awaiting PO" else rng.choice(phase_2) if status not in ("Lost", _NO_BID)
                 else _PO_LOST if status == "Lost" else _NO_BID)
        rows.append({
            "id": -n, "Reference": f"INQ-{received:%y}-{200 + n}", "Project": name,
            "Customer": rng.choice(_DEMO_CUSTOMERS), "Nature": nature, "Received": received,
            "Lead by": rng.choices(_LEAD_SOURCES, [4, 3, 2, 2])[0],
            "Engineer": _NOT_ASSIGNED if status == "Preparing quote" and age < 4 else rng.choice(_ENGINEERS),
            "Via": rng.choice(["Email", "Email", "Phone", "Tender / portal", "Site visit"]), "Contact": "—",
            "Status": status, "Stage": stage, "Health": "Closed" if status in ("Lost", _NO_BID) else
            rng.choices(["On track", "Needs attention", "At risk"], [6, 2, 1])[0],
            "Proposal due": due, "Days to due": (due - today).days if status == "Preparing quote" else None,
            "Submitted on": submitted, "Follow-up by": "—",
            "PO status": {"Won (PO received)": "Received", "Lost": "Lost"}.get(status, "Awaiting"),
            "Proposal delay": rng.choices(_DELAY_REASONS, [4, 5, 2, 4, 3, 2, 1])[0]
            if (submitted and submitted > due) or (status == "Preparing quote" and due < today) else None,
            "PO delay": rng.choices(_DELAY_REASONS, [1, 1, 5, 3, 3, 4, 1])[0]
            if status == "Quoted · awaiting PO" and rng.random() < 0.6 else None,
            "Lost reason": rng.choices(_LOSS_REASONS, [5, 2, 2, 3, 1, 1, 1])[0] if status == "Lost" else None,
            "Delay days": (lambda r: r.choice([3, 5, 7, 9, 12, 16, 21]) if r.random() < 0.35 else 0)(random.Random(n * 7))
            if status in ("Preparing quote", "Quoted · awaiting PO") else None,
            "Feedback": random.Random(n * 3).choice(_FEEDBACK_TYPES[:5]) if status == "Quoted · awaiting PO" else None,
            "Next follow-up": date.fromordinal(today.toordinal() + random.Random(n * 5).randint(-4, 10))
            if status == "Quoted · awaiting PO" else None,
            "Late stage": random.Random(n * 7 + 1).choice(phase_1) if status == "Preparing quote"
            else _STAGE_TITLES["po"] if status == "Quoted · awaiting PO" else "",
            "No-bid reason": random.Random(n).choices(_NO_BID_REASONS, [4, 2, 3, 2, 1, 2, 1, 1, 1])[0]
            if status == _NO_BID else None,
            "Margin %": round(rng.uniform(12, 38)) if status not in ("Preparing quote", _NO_BID) else None,
        })
    return pd.DataFrame(rows)


_CARD = 290    # chart cards
_TABLE_CARD = 270


def _dashboard() -> None:
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        st.markdown("## Leads dashboard", width="content")
        st.caption(date.today().strftime("%A, %d %B %Y"), width="stretch")
        filters_slot = st.container(width="content")
        demo = st.toggle("Demo data", value=False, key="dash_demo", width="content",
                         help="Adds sample inquiries so the charts can be presented. They exist only on this "
                              "page: they are never saved and never appear on Projects or the Project Tracker.")
    projects = _saved_projects()
    frames = [_leads_frame(projects)] if projects else []
    if demo:
        frames.append(_demo_leads())
    if not frames:
        st.info("No inquiries yet. Add one on the **Leads** page, or turn on **Demo data**.")
        return
    everything = pd.concat(frames, ignore_index=True)
    margin_clients = _margin_clients(everything)
    with filters_slot:
        frame = _dashboard_filters(everything)
    if frame.empty:
        st.warning("No inquiries match these filters.")
        return
    st.session_state.projectflow_lead_frame = frame
    _lead_tiles(frame)

    cards = st.columns(4, gap="small")
    with cards[0].container(border=True, height=_CARD):
        st.markdown("**Lead status**", help="Click a status to list its inquiries under Recent inquiries.")
        status_event = st.altair_chart(_status_donut(frame), width="stretch", on_select="rerun", key="dash_status")
    with cards[1].container(border=True, height=_CARD):
        by_nature, by_month = st.tabs(["By nature", "New per month"])
        with by_nature:
            st.altair_chart(_nature_chart(frame), width="stretch")
        with by_month:
            st.altair_chart(_monthly_chart(frame), width="stretch")
    with cards[2].container(border=True, height=_CARD):
        st.markdown("**Leads by sender**", help="Bar colours follow Lead status.")
        st.altair_chart(_people_chart(frame, "Lead by", _LEAD_SOURCES), width="stretch")
    with cards[3].container(border=True, height=_CARD):
        _assign_panel()

    table_height = _TABLE_CARD - 75
    cards = st.columns(3, gap="small")
    with cards[0].container(border=True, height=_TABLE_CARD):
        late = frame[frame["Delay days"].fillna(0) > 0].sort_values("Delay days", ascending=False)
        due_tab, waiting_tab, late_tab = st.tabs(["Proposals due", "Awaiting PO",
                                                  f"Behind schedule ({len(late)})" if len(late) else "Behind schedule"])
    with late_tab:
        if late.empty:
            st.caption("No lead is behind its planned schedule. Plan each lead in **Project Tracker → "
                       "Schedule & Gantt chart**.")
        else:
            st.dataframe(late[["Project", "Late stage", "Delay days"]], height=table_height - 10, hide_index=True,
                         width="stretch", column_config={**_LEAD_COLUMNS,
                         "Late stage": st.column_config.TextColumn("Stage", width=120),
                         "Delay days": st.column_config.NumberColumn("Late by", format="%d days", width=80)})
    with due_tab:
        due = frame[frame["Status"] == "Preparing quote"].dropna(subset=["Days to due"]).sort_values("Days to due")
        if due.empty:
            st.caption("No open inquiry has a bid due date. Set it in the **Bid due date** column on the "
                       "**Leads** page.")
        else:
            due = due.assign(Priority=due["Days to due"].map(_priority))
            st.dataframe(due[["Project", "Proposal due", "Priority"]], height=table_height - 10,
                         hide_index=True, width="stretch", column_config=_LEAD_COLUMNS)
    with waiting_tab:
        waiting = frame[frame["Status"] == "Quoted · awaiting PO"]
        if waiting.empty:
            st.caption("No quoted inquiry is waiting for a PO.")
        else:
            today = date.today()
            waiting = waiting.assign(**{"Days waiting": waiting["Submitted on"].map(
                lambda d: (today - d).days if d and not pd.isna(d) else None)})
            st.dataframe(waiting[["Project", "Days waiting", "Feedback", "Next follow-up"]].sort_values(
                "Days waiting", ascending=False), height=table_height - 10, hide_index=True, width="stretch",
                column_config={**_LEAD_COLUMNS, "Feedback": st.column_config.TextColumn(width=120),
                               "Next follow-up": st.column_config.DateColumn("Follow-up", format="DD MMM", width=75)})
    with cards[1].container(border=True, height=_TABLE_CARD):
        delay_tab, loss_tab, no_bid_tab, margin_tab = st.tabs(["Why delayed", "Why POs lost", "Why no bid",
                                                                "Winning margin"])
        with delay_tab:
            chart = _delay_chart(frame)
            if chart is None:
                st.caption("No late proposals or POs. When one is late, record the reason on the **Proposal "
                           "submission** or **PO** stage in the **Project Tracker**.")
            else:
                st.altair_chart(chart, width="stretch")
        with loss_tab:
            chart = _loss_chart(frame)
            if chart is None:
                st.caption("No lost POs.")
            else:
                st.altair_chart(chart, width="stretch")
        with no_bid_tab:
            chart = _no_bid_chart(frame)
            if chart is None:
                st.caption("No declined inquiries. When we decide not to quote, set the lead's stage to "
                           f"**{_NO_BID}** on the **Leads** page and pick the reason.")
            else:
                st.altair_chart(chart, width="stretch")
        with margin_tab:
            chart, overall = _margin_chart(frame, margin_clients)
            if chart is None:
                st.caption("Average winning margin appears once a won project has its **Profit margin** stage "
                           "filled in.")
            else:
                st.caption(f"Average profit margin on won POs · overall **{overall:.0f}%**"
                           + (" · top 8 clients by POs won" if _won_margins(frame)["Customer"].nunique() > 8 else ""))
                st.altair_chart(chart, width="stretch")
    with cards[2].container(border=True, height=_TABLE_CARD):
        status = _selected(status_event, "status", "Status")
        recent_tab, customers_tab, activity_tab = st.tabs(
            [status or "Recent inquiries", "Customers", "Activity"])
        with recent_tab:
            recent = _by_received(frame[frame["Status"] == status] if status else frame)
            st.dataframe(recent[["Project", "Customer", "Received"]], height=table_height - 10, hide_index=True,
                         width="stretch", column_config=_LEAD_COLUMNS)
        with customers_tab:
            st.dataframe(_customer_overview(frame), height=table_height - 10, hide_index=True, width="stretch",
                         column_config={"Win rate": st.column_config.ProgressColumn(
                             "Win rate", min_value=0, max_value=100, format="%d%%")})
        with activity_tab:
            # Lead and project events only: money entries (expenses, budgets) stay on Procurement.
            activity = [a for a in _data().get("activity", []) if "PKR" not in a["event"]]
            for entry in reversed(activity[-8:]):
                st.markdown(f"- {entry['event']} :gray[· {entry['date'].strftime('%d %b %Y')}]")
            if not activity:
                st.caption("Activity appears here as inquiries and records are added.")


def _projects() -> None:
    title_col, action_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        st.title("Leads")
    with action_col:
        with st.container(horizontal_alignment="right"):
            st.button(
                "Add new lead",
                type="primary",
                icon=":material/add:",
                key="add_project_row",
                on_click=_add_project_row,
            )
    st.write("Every inquiry and tender from first contact to delivery: who sent it, the assigned engineer, "
             "stage and health. Upload tender documents with the 📂 button.")
    if not _admin():
        st.caption(":material/visibility: You see the leads you entered, sent, or are the engineer on. "
                   "You can edit and delete the leads you entered.")
    _project_editor_rows()
    st.caption("Click the edit button to change a lead. In edit mode, pick from each dropdown or type a new "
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
            if not _can_change_file(file):
                continue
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
        st.info("No saved projects yet. Add and save a lead on the **Leads** page first.")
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
        ("due_date", "Bid due date (proposal deadline)", "date"),
        ("bid_decision", "Bid decision", "select", _BID_DECISIONS),
        ("no_bid_reason", "If no bid: reason", "select", [_NONE, *_NO_BID_REASONS]),
        ("no_bid_note", "No-bid details (e.g. tender terms we can't meet)", "textarea"),
    ]),
    ("site_survey", "Site survey visits", "Date", "Responsible", []),
    ("architecture", "System architecture", "Date", "Prepared by", [
        ("summary", "Architecture summary", "textarea"),
    ]),
    ("boq", "BOQ", "Date", "Prepared by", [("boq_total", "BOQ total (PKR)", "money")]),
    ("sourcing", "Sourcing", "Date", "Sourced by", []),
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
        ("delay_reason", "If submitted late: reason for delay", "select", [_NONE, *_DELAY_REASONS]),
        ("delay_note", "Delay details", "text"),
    ]),
    ("po", "Purchase order (PO)", "PO date", "Followed up by", [
        ("po_status", "PO status", "select", ["Awaiting", "Received", "On hold", "Lost"]),
        ("po_number", "PO number", "text"),
        ("po_value", "PO value (PKR)", "money"),
        ("delay_reason", "If the PO is delayed: reason", "select", [_NONE, *_DELAY_REASONS]),
        ("loss_reason", "If lost: why the PO was not awarded", "select", [_NONE, *_LOSS_REASONS]),
        ("delay_note", "Delay / loss details", "text"),
        # Client feedback while the PO has not come (or after it was lost)
        ("feedback_date", "If PO not received: client feedback date", "date"),
        ("feedback_from", "Feedback from (client contact)", "text"),
        ("feedback_type", "Client feedback", "select", [_NONE, *_FEEDBACK_TYPES]),
        ("competitor", "Awarded to (competitor), if known", "text"),
        ("competitor_price", "Competitor price (PKR), if known", "money"),
        ("feedback", "Feedback details", "textarea"),
        ("next_follow_up", "Next follow-up date", "date"),
    ]),
    # ---- Phase 2: project execution (after the PO) ----
    # Purchase request: budget approval (by the CEO) and procurement in one stage
    ("budget", "Purchase request (PR)", "Approved on", "Approved by", [
        ("pr_number", "PR number", "text"),
        ("requested_by", "Requested by", "text"),
        ("budget_amount", "Approved budget (PKR)", "money"),
    ]),
    ("detailed_design", "Detailed design", "Date", "Prepared by", []),
    ("site_visits", "Site visits", "Date", "Responsible", []),
    ("delivery", "Delivery, testing & handover", "Handover date", "Handed over by", [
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

_PHASE_1 = ["inquiry", "site_survey", "architecture", "boq", "sourcing", "drawings", "cost_sheet", "margin", "submission", "po"]
_PHASE_2 = ["budget", "detailed_design", "site_visits", "delivery"]
_PHASES = [("Phase 1 · Inquiry to PO", _PHASE_1), ("Phase 2 · Project execution (after PO)", _PHASE_2)]
assert [key for key, *_ in _LIFECYCLE] == _PHASE_1 + _PHASE_2
_STAGE_TITLES = {key: title for key, title, *_ in _LIFECYCLE}
_VISIT_STAGES = {"site_survey": "Before PO", "site_visits": "After PO"}  # both read the one list of visits
_PO_LOST = "PO lost"
# Lead stages: the tracker stages in order, but between proposal submission and PO the lead is "Awaiting PO".
_AWAITING_PO = "Awaiting PO"
_LEAD_STAGE_NAMES = {"po": _AWAITING_PO}
_PROJECT_STAGES = [_LEAD_STAGE_NAMES.get(key, title) for key, title, *_ in _LIFECYCLE] + ["Completed", _PO_LOST, _NO_BID]


def _lifecycle(project_id: int) -> dict:
    return _data()["lifecycle"].setdefault(project_id, {})


def _stage(project_id: int, key: str) -> dict:
    return _lifecycle(project_id).setdefault(key, {})


def _stage_status(project_id: int, key: str) -> str:
    return _lifecycle(project_id).get(key, {}).get("status", "Not started")


def _po_status(project_id: int) -> str:
    po = _lifecycle(project_id).get("po", {})
    if po.get("po_status"):
        return po["po_status"]
    return "Received" if po.get("status") == "Done" else "Awaiting"


def _declined(project_id: int) -> bool:
    return _lifecycle(project_id).get("inquiry", {}).get("bid_decision") == _NO_BID


def _po_received(project_id: int) -> bool:
    return _po_status(project_id) == "Received"


def _visit_phase(project_id: int, visit: dict) -> str:
    """Before PO or After PO: as set on the visit, otherwise worked out from the PO date."""
    if visit.get("phase") in ("Before PO", "After PO"):
        return visit["phase"]
    if not _po_received(project_id):
        return "Before PO"
    po_date = _lifecycle(project_id).get("po", {}).get("date")
    if po_date and visit.get("date") and visit["date"] < po_date:
        return "Before PO"
    return "After PO"


def _phase_visits(project_id: int, phase: str) -> list[dict]:
    visits = _lifecycle(project_id).get("site_visits", {}).get("visits", [])
    return [v for v in visits if _visit_phase(project_id, v) == phase]


def _stage_settled(project_id: int, key: str, status: str) -> bool:
    """A stage no longer holding the project back. Site visits happen alongside the other work,
    so once a visit of that phase is recorded they don't keep the project at that stage."""
    if status in _CLOSED:
        return True
    return key in _VISIT_STAGES and bool(_phase_visits(project_id, _VISIT_STAGES[key]))


def _current_stage(project_id: int, statuses: dict) -> str:
    """Before the PO: the first open Phase 1 stage. After the PO: the first open Phase 2 stage."""
    if _declined(project_id):
        return _NO_BID
    if _po_status(project_id) == "Lost":
        return _PO_LOST
    keys = _PHASE_2 if _po_received(project_id) else _PHASE_1
    return next((_LEAD_STAGE_NAMES.get(key, _STAGE_TITLES[key]) for key in keys if not _stage_settled(project_id, key, statuses[key])),
                "Completed")


def _sync_project_progress(project_id: int) -> None:
    """Project stage = first open lifecycle stage; progress = share of closed stages."""
    row = next((r for r in _data()["projects"] if r["id"] == project_id), None)
    if row is None:
        return
    statuses = {key: _stage_status(project_id, key) for key, *_ in _LIFECYCLE}
    settled = sum(_stage_settled(project_id, key, status) for key, status in statuses.items())
    row["progress"] = round(settled / len(statuses) * 100)
    row["stage"] = _current_stage(project_id, statuses)
    if row["stage"] in (_NO_BID, _PO_LOST):
        row["health"] = "Closed"  # nothing left to track
    elif row.get("health") == "Closed" and row["stage"] != "Completed":
        row["health"] = "On track"  # reopened
    # Let the Projects page rebuild these widgets from the new values.
    for field in ("stage", "progress", "health"):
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
    st.title("Procurement")
    st.write("What is spent on each project, with every expense and its receipts.")
    project = _select_project("costs_project")
    if project is None:
        return
    pid = project["id"]
    rows = _expenses(pid)
    st.subheader("Actual cost spent")
    budget = float(_stage(pid, "budget").get("budget_amount") or 0)
    total = f"Total spent: **{_money(_actual_cost(pid))}** across **{len(rows)}** entries"
    if budget:
        total += f" · **{_actual_cost(pid) / budget * 100:.0f}%** of the approved budget {_money(budget)}"
    st.markdown(total + "  \n:gray[BOQ cost, quoted price and profit are compared on the **Dashboard**.]")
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
                    if not _can_change(row, pid):
                        cols[6].markdown(":gray[:material/lock:]", help=_owner_note(row))
                        continue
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
    elif key == "sourcing":
        _sourcing_panel(project)
    elif key == "drawings":
        items = _design_items(pid)
        files = sum(len(item["attachments"]) for item in items)
        st.caption(f"Design items: **{len(items)}** · drawings attached to them: **{files}** · "
                   "manage them on **Design & reviews**.")
    elif key == "cost_sheet":
        cost = _stage(pid, "cost_sheet").get("total_cost", 0.0)
        hint = f" · without-GST cost + {_GST_RATE:g}% GST = **{_money(cost * (1 + _GST_RATE / 100))}**" if cost else ""
        sourced = _sourcing_totals(pid)["landed"]
        hint += f" · landed cost from sourcing: **{_money(sourced)}**" if sourced else ""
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
        st.caption(f"Cost entries for this project: **{len(_expenses(pid))}** · spent "
                   f"**{_money(_actual_cost(pid))}** · manage them on **Procurement**.")
    elif key == "budget":
        budget = float(_stage(pid, "budget").get("budget_amount") or 0)
        spent = _actual_cost(pid)
        text = f"Spent so far **{_money(spent)}** across **{len(_expenses(pid))}** cost entries"
        if budget:
            text += f" · **{spent / budget * 100:.0f}%** of the approved budget **{_money(budget)}**"
        st.caption(text + " · record what is bought on the **Procurement** page.")
    elif key == "detailed_design":
        items = _design_items(pid)
        approved = sum(item["status"] == "Approved" for item in items)
        st.caption(f"Design items: **{len(items)}** · approved **{approved}** · manage them on **Design & reviews**. "
                   "Mark this stage *Not applicable* if the design was finished before the PO.")
    elif key == "po":
        record = _lifecycle(pid).get("po", {})
        if _po_status(pid) != "Received" and (pid, "po") not in _stage_editing():
            _feedback_table(record)
    elif key == "delivery":
        rows = _deliveries(pid)
        done = sum(r["result"] in {"Completed / passed", "Accepted by client"} for r in rows)
        issues = sum(r["result"] in {"Issues found", "Rejected"} for r in rows)
        st.caption(f"FAT: **{_test_result(pid, 'fat')}** · SAT: **{_test_result(pid, 'sat')}** · open punch points "
                   f"**{_open_punch(pid)}** · delivery / testing entries: **{len(rows)}** (completed **{done}**, "
                   f"issues **{issues}**) · manage them on **Delivery & testing**.")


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
    if kind == "date":
        return st.date_input(label, value=current or None, format="DD/MM/YYYY", key=key)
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
    if kind == "date":
        return value.strftime("%d %b %Y")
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
        if value not in (None, "", 0, 0.0, _NONE):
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


# PO stage: "Received" shows the PO details; anything else opens the client feedback form.
# "Not received" is stored as "Awaiting" (the value older entries and the dashboard use).
_PO_CHOICES = ["Received", "Not received", "On hold", "Lost"]
_PO_STORED = {"Not received": "Awaiting"}
_PO_SHOWN = {"Awaiting": "Not received"}
_PO_RECEIVED_FIELDS = ["approved_by", "po_number", "po_value"]
_FEEDBACK_ENTRY = ["feedback_date", "feedback_from", "feedback_type", "feedback", "next_follow_up"]
_PO_FEEDBACK_FIELDS = {
    "Not received": ["delay_reason", *_FEEDBACK_ENTRY, "delay_note"],
    "On hold": ["delay_reason", *_FEEDBACK_ENTRY, "delay_note"],
    "Lost": ["loss_reason", "competitor", "competitor_price", *_FEEDBACK_ENTRY, "delay_note"],
}


def _feedback_log(record: dict) -> list[dict]:
    """Every client feedback on a PO that has not come, oldest first (older single entries included)."""
    log = list(record.get("feedback_log") or [])
    if not log and any(record.get(f) not in (None, "", _NONE) for f in ("feedback_type", "feedback")):
        log = [{name: record.get(name) for name in _FEEDBACK_ENTRY}]
    return log


def _feedback_frame(log: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{
        "Date": e.get("feedback_date"), "From (client)": e.get("feedback_from") or "",
        "PO status": _PO_SHOWN.get(e.get("status"), e.get("status") or ""),
        "Feedback": _reason(e.get("feedback_type")) or "", "Details": e.get("feedback") or "",
        "Next follow-up": e.get("next_follow_up"), "Logged by": users.display_name(e.get("by")) if e.get("by") else "",
    } for e in reversed(log)])


def _feedback_table(record: dict) -> None:
    log = _feedback_log(record)
    if log:
        st.markdown(f"**Client feedback history ({len(log)})**")
        st.dataframe(_feedback_frame(log), hide_index=True, width="stretch",
                     column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                    "Next follow-up": st.column_config.DateColumn(format="DD MMM YYYY"),
                                    "Details": st.column_config.TextColumn(width="large")})


def _stage_form(project: dict, key: str, title: str, date_label: str, person_label: str, fields: list) -> None:
    pid = project["id"]
    record = _stage(pid, key)
    form = f"lifecycle_{pid}_{key}"
    version = _form_version(form)
    k = lambda name: f"{form}_{name}_{version}"
    po_choice = None
    if key == "po":  # outside the form, so the right fields appear as soon as it is changed
        st.markdown(f"**Edit stage · {title}**")
        po_choice = st.segmented_control(
            "PO status", _PO_CHOICES, required=True, key=k("po_choice"),
            default=_PO_SHOWN.get(record.get("po_status") or "Awaiting", record.get("po_status") or "Not received"))
        if po_choice != "Received":
            _feedback_table(record)
        names = _PO_RECEIVED_FIELDS if po_choice == "Received" else _PO_FEEDBACK_FIELDS[po_choice]
        specs = {spec[0]: spec for spec in fields}
        fields = [specs[name] for name in names if name in specs]
    with st.form(f"{form}_form_{version}"):
        if po_choice and po_choice != "Received":
            st.markdown(f"**Client feedback** · PO {po_choice.lower()}  \n"
                        ":gray[Log each follow-up with the client: it is added to the history above.]")
        elif not po_choice:
            st.markdown(f"**Edit stage · {title}**")
        cols = st.columns(3)
        with cols[0]:
            status = st.selectbox(
                "Stage status", _STATUS_OPTIONS,
                index=_STATUS_OPTIONS.index(record.get("status", "Not started")), key=k("status"),
            )
        with cols[1]:
            if po_choice and po_choice != "Received":
                when = record.get("date")  # the PO date stays empty until the PO comes
                st.date_input("Follow-up date", value=date.today(), format="DD/MM/YYYY", key=k("feedback_date"))
            else:
                when = st.date_input(date_label, value=record.get("date"), format="DD/MM/YYYY", key=k("date"))
        with cols[2]:
            person = st.text_input(person_label, value=record.get("person", ""), key=k("person")).strip()
        new_entry = po_choice and po_choice != "Received"
        values = {}
        for spec in fields:
            if new_entry and spec[0] == "feedback_date":
                values["feedback_date"] = st.session_state.get(k("feedback_date"))
                continue
            # a new feedback starts empty; reasons and competitor keep what was saved
            current = None if new_entry and spec[0] in _FEEDBACK_ENTRY else record.get(spec[0])
            values[spec[0]] = _field_widget(spec, current, k(spec[0]), pid)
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
        if po_choice:
            values["po_status"] = _PO_STORED.get(po_choice, po_choice)
            if po_choice != "Received":
                entry = {name: values.pop(name, None) for name in _FEEDBACK_ENTRY}
                entry["feedback_date"] = st.session_state.get(k("feedback_date")) or date.today()
                if any(entry.get(f) not in (None, "", _NONE) for f in ("feedback_type", "feedback", "feedback_from")):
                    log = _feedback_log(record)
                    log.append({**entry, "status": values["po_status"], "by": _me() or ""})
                    record["feedback_log"] = log
                    values.update(entry)  # the latest feedback also shows on the Dashboard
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
                if _can_change(visit, project["id"]):
                    st.button("Edit", icon=":material/edit:", key=f"{form}_edit", on_click=editing.add, args=(vid,))
                    with st.popover("Delete", icon=":material/delete:", key=f"{form}_delete"):
                        st.write(f"Delete **visit {number}** and its attachments? This can't be undone.")
                        st.button("Yes, delete", type="primary", icon=":material/delete:", key=f"{form}_confirm",
                                  on_click=_delete_site_visit, args=(visits, vid))
                else:
                    st.markdown(":gray[:material/lock:]", help=_owner_note(visit), width="content")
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
            cols = st.columns([3, 1])
            purpose = cols[0].text_input("Purpose", value=visit.get("purpose", ""), key=k("purpose")).strip()
            phases = ["Before PO", "After PO"]
            phase = cols[1].selectbox("Phase", phases, index=phases.index(_visit_phase(project["id"], visit)),
                                      key=k("phase"))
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
        visit.update(date=when, by=by, purpose=purpose, notes=notes, phase=phase)
        files.extend(_files_from_upload(uploads))
        editing.discard(vid)
        _visits_started(project["id"])
        _sync_project_progress(project["id"])
        _reset_form(form)
        _notify(f"{project['project']} · site visit {number} saved")


def _set_site_visits_status(project_id: int, key: str, status: str) -> None:
    record = _stage(project_id, key)
    record["status"] = status
    if status == "Done" and not record.get("date"):
        record["date"] = date.today()
    _sync_project_progress(project_id)
    st.session_state.projectflow_notice = f"{_STAGE_TITLES[key]} · {status.lower()}"
    _save_changes()


def _site_visits_status(project: dict, key: str, record: dict) -> None:
    pid = project["id"]
    status = record.get("status", "Not started")
    has_visits = bool(_phase_visits(pid, _VISIT_STAGES[key]))
    if status == "Done":
        st.caption("All visits of this stage are done.")
        st.button("Reopen", icon=":material/undo:", key=f"visits_reopen_{pid}_{key}",
                  on_click=_set_site_visits_status, args=(pid, key, "In progress" if has_visits else "Not started"))
    elif has_visits:
        st.button(f"Mark {_STAGE_TITLES[key].lower()} done", icon=":material/task_alt:", key=f"visits_done_{pid}_{key}",
                  on_click=_set_site_visits_status, args=(pid, key, "Done"))


def _visits_started(project_id: int) -> None:
    """Once a visit of a phase is recorded, that phase's visits stage is at least In progress."""
    changed = False
    for key, phase in _VISIT_STAGES.items():
        if _phase_visits(project_id, phase) and _stage_status(project_id, key) == "Not started":
            _stage(project_id, key)["status"] = "In progress"
            changed = True
    if changed:
        _sync_project_progress(project_id)


def _site_visits(project: dict, key: str = "site_visits") -> None:
    pid = project["id"]
    phase = _VISIT_STAGES[key]
    visits = _stage(pid, "site_visits").setdefault("visits", [])
    shown = _phase_visits(pid, phase)
    st.markdown(f"**Visits {phase} ({len(shown)})**")
    if not shown:
        st.caption("No visits yet.")
    for index, visit in enumerate(shown, start=1):
        _site_visit_card(project, visits, visit, index)
    form = f"site_visit_{pid}_{key}"
    adding = st.session_state.setdefault("projectflow_adding_visit", set())
    if (pid, key) not in adding:
        st.button("Add site visit", icon=":material/add:", key=f"{form}_open",
                  on_click=adding.add, args=((pid, key),))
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
        adding.discard((pid, key))
        _reset_form(form)
        st.rerun()
    if submitted:
        if not by or not purpose:
            st.error("Enter who visited and the purpose of the visit.")
            return
        visits.append({"id": uuid.uuid4().hex, "date": when, "by": by, "purpose": purpose, "notes": notes,
                       "phase": phase, "attachments": _files_from_upload(uploads), "created_by": _me() or ""})
        adding.discard((pid, key))
        _visits_started(pid)
        _reset_form(form)
        _notify(f"{project['project']} · site visit added · {purpose}")


def _open_stages() -> dict:
    """Which stage sections the user opened or closed, so they stay that way between pages."""
    return st.session_state.setdefault("projectflow_open_stages", {})


def _remember_stage_panel(panel: str) -> None:
    _open_stages()[panel] = bool(st.session_state.get(panel))


# Stage line on the Project Tracker: one dot per stage, coloured up to where the project is now.
_STEP_COLORS = {"done": "#1f9d61", "current": "#257de0", "late": "#ec4647", "todo": "#c3cad5"}
_STEPPER_CSS = """
<style>
.pf-stepper{font-family:inherit;overflow-x:auto;padding:4px 2px 2px}
.pf-phases,.pf-steps{display:flex;min-width:980px}
.pf-phase{font-size:11px;font-weight:600;color:#5b6575;text-transform:uppercase;letter-spacing:.04em;
  padding:0 6px 6px;border-bottom:1px solid #e3e7ee;margin:0 4px 12px}
.pf-steps{list-style:none;margin:0;padding:0}
.pf-step{position:relative;flex:1 1 0;text-align:center;padding:0 2px;min-width:0}
.pf-step::after{content:"";position:absolute;top:12px;left:50%;width:100%;height:3px;background:#dfe4eb;z-index:0}
.pf-step:last-child::after{display:none}
.pf-step.fill::after{background:#1f9d61}
.pf-step.gap::after{background:repeating-linear-gradient(90deg,#c3cad5 0 6px,transparent 6px 10px)}
.pf-dot{position:relative;z-index:1;box-sizing:border-box;width:26px;height:26px;border-radius:50%;margin:0 auto;
  display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:700;line-height:1;
  background:#fff;border:3px solid #c3cad5;color:#fff}
.pf-step.done .pf-dot{background:#1f9d61;border-color:#1f9d61}
.pf-step.na .pf-dot{background:#fff;border:3px dashed #a9b2bf;color:#8a94a3}
.pf-step.current .pf-dot{background:#257de0;border-color:#257de0;box-shadow:0 0 0 5px rgba(37,125,224,.22)}
.pf-step.late .pf-dot{background:#ec4647;border-color:#ec4647;box-shadow:0 0 0 5px rgba(236,70,71,.2)}
.pf-step.stopped .pf-dot{background:#6b7280;border-color:#6b7280}
.pf-step.parallel .pf-dot{border-color:#257de0}
.pf-lbl{display:block;margin-top:8px;font-size:11.5px;line-height:1.25;color:#3d4655;overflow-wrap:anywhere}
.pf-step.todo .pf-lbl,.pf-step.na .pf-lbl{color:#8a94a3}
.pf-step.current .pf-lbl{color:#1d63b8;font-weight:700}
.pf-step.late .pf-lbl{color:#c8292a;font-weight:700}
.pf-sub{display:block;margin-top:2px;font-size:10.5px;color:#8a94a3}
.pf-step.current .pf-sub{color:#1d63b8}
.pf-step.late .pf-sub{color:#c8292a}
.pf-legend{display:flex;flex-wrap:wrap;gap:14px;margin-top:12px;font-size:11.5px;color:#5b6575}
.pf-legend span{display:inline-flex;align-items:center;gap:5px}
.pf-legend i{display:inline-block;width:11px;height:11px;border-radius:50%;box-sizing:border-box}
</style>
"""


def _stage_stepper(pid: int, statuses: dict, current: str) -> None:
    """A line of dots, one per stage: done (green), the current stage (blue, red when behind its plan),
    not applicable (dashed) and still to come (grey). Hover a dot for its status and date."""
    from html import escape

    keys = _PHASE_1 + _PHASE_2
    names = {k: _LEAD_STAGE_NAMES.get(k, _STAGE_TITLES[k]) for k in keys}
    stopped_at = "inquiry" if current == _NO_BID else "po" if current == _PO_LOST else None
    current_key = stopped_at or next((k for k in keys if names[k] == current), None)
    reached = keys.index(current_key) if current_key else len(keys)  # "Completed": everything reached

    items = []
    for i, key in enumerate(keys):
        status = statuses[key]
        record = _lifecycle(pid).get(key, {})
        when = record.get("date")
        sub = when.strftime("%d %b") if when and status == "Done" else ""
        if key == stopped_at:
            state, mark, sub = "stopped", "✕", current
        elif key == current_key:
            delay = _stage_delay(pid, key)
            state, mark = ("late", "!") if delay else ("current", "")
            sub = f"{delay} days late" if delay else "Now"
        elif status == "Not applicable":
            state, mark = "na", "–"
        elif _stage_settled(pid, key, status):
            state, mark = "done", "✓"
        elif status == "In progress":
            state, mark = "parallel", ""
            sub = "In progress"
        else:
            state, mark = "todo", ""
        if stopped_at and i > reached:
            state, mark, sub = "todo", "", ""
        fill = "fill" if i < reached and not (stopped_at and i >= reached) else ""
        tip = f"{i + 1}. {_STAGE_TITLES[key]}: {status}" + (f" · {when:%d %b %Y}" if when else "")
        items.append(f'<li class="pf-step {state} {fill}" title="{escape(tip)}">'
                     f'<span class="pf-dot">{mark}</span><span class="pf-lbl">{escape(names[key])}</span>'
                     f'<span class="pf-sub">{escape(sub) or "&nbsp;"}</span></li>')

    phase_1, phase_2 = len(_PHASE_1), len(_PHASE_2)
    legend = "".join(
        f'<span><i style="{style}"></i>{label}</span>' for style, label in [
            (f"background:{_STEP_COLORS['done']}", "Done"),
            (f"background:{_STEP_COLORS['current']}", "Current stage"),
            (f"background:{_STEP_COLORS['late']}", "Current stage, behind schedule"),
            (f"border:3px solid {_STEP_COLORS['current']}", "In progress alongside"),
            ("border:2px dashed #a9b2bf", "Not applicable"),
            (f"border:3px solid {_STEP_COLORS['todo']}", "To come"),
        ])
    st.html(
        _STEPPER_CSS
        + '<div class="pf-stepper">'
        + f'<div class="pf-phases"><div class="pf-phase" style="flex:{phase_1}">Phase 1 · Inquiry to PO</div>'
        + f'<div class="pf-phase" style="flex:{phase_2}">Phase 2 · Execution</div></div>'
        + f'<ol class="pf-steps">{"".join(items)}</ol>'
        + f'<div class="pf-legend">{legend}</div></div>'
    )


def _save_assignments(project: dict, form: str) -> None:
    pid = project["id"]
    if not _can_assign(project):
        return
    changes = []
    for key, title, *_ in _LIFECYCLE:
        chosen = list(st.session_state.get(f"{form}_{key}") or [])
        if chosen == _stage_assignees(pid, key):
            continue
        record = _stage(pid, key)
        record.update(assignees=chosen, assigned_by=_me() or "", assigned_on=date.today())
        changes.append(f"{title}: " + (", ".join(users.display_name(u) for u in chosen) or "nobody"))
    if changes:
        _log(f"Stages assigned · {project['project']} · " + " · ".join(changes) + f" · by {_current_user()}")
        st.session_state.projectflow_notice = f"Assignments saved for {project['project']}."
    else:
        st.session_state.projectflow_notice = "No changes to the assignments."


def _team_panel(project: dict) -> None:
    """Team lead of the lead, and who is assigned to each stage."""
    pid = project["id"]
    lead = project.get("assigned_to")
    st.markdown(f"**Team lead:** {lead or ':orange[not assigned yet]'}"
                + (f"  \n:gray[{_assignment_note(project)}]" if lead and _assignment_note(project) else ""))
    st.caption("The team lead (set in the Team lead column on the **Leads** page) hands out the stages to team "
               "members. Each person sees this lead, gets the stage under **My tasks**, and edits the stages "
               "assigned to them.")
    people = users.people()
    if not _can_assign(project):
        rows = [{"Stage": title, "Assigned to": ", ".join(users.display_name(u) for u in _stage_assignees(pid, key))
                 or "—"} for key, title, *_ in _LIFECYCLE]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(":material/lock: Only the team lead, the person who entered the lead, or an admin can change these.")
        return
    form = f"team_{pid}_{_form_version(f'team_{pid}')}"
    with st.form(form, border=False):
        for phase_title, keys in _PHASES:
            st.markdown(f"**{phase_title}**")
            cols = st.columns(2)
            for i, key in enumerate(keys):
                current = _stage_assignees(pid, key)
                options = list(dict.fromkeys([*people, *current]))
                cols[i % 2].multiselect(_STAGE_TITLES[key], options, default=current, format_func=users.display_name,
                                        placeholder="Assign people", key=f"{form}_{key}")
        st.form_submit_button("Save assignments", type="primary", icon=":material/group_add:",
                              on_click=_save_assignments, args=(project, form))


def _assignee_text(project_id, key: str) -> str:
    names = [users.display_name(u).split()[0] for u in _stage_assignees(project_id, key)]
    return ("  ·  " + ", ".join(names)) if names else ""


def _tracker() -> None:
    st.title("Project Tracker")
    st.write("Follow each inquiry from the first contact to delivery. Save each stage as it moves forward.")
    project = _select_project("tracker_project")
    if project is None:
        return
    pid = project["id"]
    _visits_started(pid)  # visits saved before this rule existed

    statuses = {key: _stage_status(pid, key) for key, *_ in _LIFECYCLE}
    current = _current_stage(pid, statuses)
    po = _stage(pid, "po")
    po_status = _po_status(pid)
    metrics = st.columns([2, 2, 1.2], vertical_alignment="center")
    metrics[0].metric("Current stage", current)
    metrics[1].metric("PO", _PO_SHOWN.get(po_status, po_status), _money(po["po_value"]) if po.get("po_value") else None, delta_color="off")
    metrics[2].download_button(
        "Project report (PDF)", data=lambda: _report_pdf(pid), on_click="ignore", type="primary",
        file_name=f"{project['project']} - report {date.today():%Y-%m-%d}.pdf".replace("/", "-"),
        mime="application/pdf", icon=":material/picture_as_pdf:", key=f"report_pdf_{pid}",
        help="Summary, schedule & Gantt chart, delays, sourcing, commercial, stages, delivery log and documents: "
             "as of today. Download it at any stage, or when the project is complete.")
    with st.container(border=True):
        _stage_stepper(pid, statuses, current)
    with st.expander("Team & assignments", icon=":material/groups:"):
        _team_panel(project)
    with st.expander("Summary", icon=":material/table_chart:"):
        _tracker_summary_table(pid, statuses)

    editing = _stage_editing()
    number = 0
    for phase_title, keys in _PHASES:
        settled = sum(_stage_settled(pid, key, statuses[key]) for key in keys)
        st.subheader(phase_title)
        st.progress(settled / len(keys), text=f"{settled} of {len(keys)} stages closed")
        if keys is _PHASE_2 and not _po_received(pid):
            started = any(statuses[key] != "Not started" for key in _PHASE_2) or _phase_visits(pid, "After PO")
            if po_status == "Lost":
                st.error("The PO was lost, so this project will not go into execution.", icon=":material/block:")
                continue
            if not started:
                st.info("Waiting for the PO. These stages open once **Purchase order (PO) → PO status** is "
                        "set to **Received**.", icon=":material/hourglass_top:")
                continue
        if keys is _PHASE_1:
            panel = f"schedule_panel_{pid}"
            delay, _ = _schedule_delay(pid)
            with st.expander("Schedule & Gantt chart" + (f"  —  {delay} days behind" if delay else ""),
                             icon=":material/view_timeline:", expanded=_open_stages().get(panel, False), key=panel,
                             on_change=_remember_stage_panel, args=(panel,)):
                _schedule_panel(project)
        for key in keys:
            number += 1
            _, title, date_label, person_label, fields = next(spec for spec in _LIFECYCLE if spec[0] == key)
            status = statuses[key]
            panel = f"stage_panel_{pid}_{key}"
            with st.expander(f"{number}. {title}  —  {status}{_assignee_text(pid, key)}", icon=_STATUS_ICONS[status],
                             expanded=_open_stages().get(panel, title == current), key=panel,
                             on_change=_remember_stage_panel, args=(panel,)):
                _stage_summary(project, key)
                record = _lifecycle(pid).get(key, {})
                if key in _VISIT_STAGES:  # no stage form here: the visits drive this stage
                    _site_visits(project, key)
                    _site_visits_status(project, key, record)
                    _attachment_list(record.get("attachments", []), f"stage_{pid}_{key}")
                    continue
                _attachment_list(record.get("attachments", []), f"stage_{pid}_{key}")
                if (pid, key) in editing and _can_edit_stage(pid, key):
                    _stage_form(project, key, title, date_label, person_label, fields)
                else:
                    _stage_details(record, date_label, person_label, fields)
                    if _can_edit_stage(pid, key):
                        st.button("Edit stage", icon=":material/edit:", key=f"stage_edit_{pid}_{key}",
                                  on_click=editing.add, args=((pid, key),))
                    else:
                        st.caption(":material/lock: This stage is assigned to "
                                   + ", ".join(users.display_name(u) for u in _stage_assignees(pid, key))
                                   + ". Only they, the team lead or an admin can edit it.")


def _tracker_summary_table(pid: int, statuses: dict) -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "#": number,
                    "Stage": title,
                    "Status": statuses[key],
                    "Date": _stage_date(pid, key),
                    "Planned finish": (lambda d: d.strftime("%d %b %Y") if d else "")(
                        _days(_lifecycle(pid).get(key, {}).get("plan_end"))),
                    "Delay (days)": _stage_delay(pid, key),
                    "By": _lifecycle(pid).get(key, {}).get("person", ""),
                    "Assigned to": ", ".join(users.display_name(u) for u in _stage_assignees(pid, key)),
                    "Files": len(_lifecycle(pid).get(key, {}).get("attachments", [])),
                }
                for number, (key, title, *_) in enumerate(_LIFECYCLE, start=1)
            ]
        ),
        hide_index=True,
        width="stretch",
    )


# ---------------------------------------------------------------------------
# Sourcing (Inquiry to PO): vendor quotations, local or import, with landed cost
# ---------------------------------------------------------------------------
# As in ERPs (Odoo / ERPNext "landed cost"): the supplier price plus freight, insurance, duties and clearing
# gives the landed cost used for costing. Sales tax and income tax paid at import are shown separately:
# for a registered company they are adjustable / recoverable, so they are not part of the cost.

_ORIGINS = ["Local", "Import"]
_CURRENCIES = ["USD", "EUR", "GBP", "CNY", "AED", "JPY", "SAR", "TRY", "CHF"]
_INCOTERMS = ["EXW", "FCA", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DDP"]
_FREIGHT_INCLUDED = {"CFR", "CIF", "CPT", "CIP", "DAP", "DDP"}  # supplier pays main freight
_FREIGHT_MODES = ["Sea", "Air", "Courier", "Road"]
_SOURCING_STATUS = ["Quotation requested", "Quotation received", "Selected", "Not selected"]
_SOURCING_BADGES = {"Quotation requested": "gray", "Quotation received": "blue", "Selected": "green",
                    "Not selected": "orange"}
# Typical import levies in Pakistan (rates depend on the HS code: check the current FBR tariff).
_IMPORT_DEFAULTS = {"insurance_pct": 1.0, "cd_pct": 0.0, "acd_pct": 0.0, "rd_pct": 0.0, "st_pct": 18.0,
                    "ast_pct": 3.0, "it_pct": 0.0}


def _sourcing_lines(project_id: int) -> list[dict]:
    return [l for l in _data().setdefault("sourcing", []) if l["project_id"] == project_id]


def _landed(line: dict) -> dict:
    """All amounts in PKR. landed = cost for costing; taxes = sales / income tax paid at import or GST."""
    qty = float(line.get("qty") or 0)
    if line.get("origin") == "Import":
        fx = float(line.get("fx_rate") or 0)
        goods = qty * float(line.get("unit_price") or 0) * fx
        freight = float(line.get("freight") or 0) * fx
        insurance = (goods + freight) * float(line.get("insurance_pct") or 0) / 100
        cif = goods + freight + insurance  # assessable value for customs
        duties = cif * sum(float(line.get(k) or 0) for k in ("cd_pct", "acd_pct", "rd_pct")) / 100
        charges = sum(float(line.get(k) or 0) for k in ("clearing", "port", "inland"))
        sales_tax = (cif + duties) * (float(line.get("st_pct") or 0) + float(line.get("ast_pct") or 0)) / 100
        income_tax = (cif + duties + sales_tax) * float(line.get("it_pct") or 0) / 100
        landed = cif + duties + charges
        return {"goods": goods, "freight": freight + insurance, "duties": duties, "charges": charges,
                "landed": landed, "taxes": sales_tax + income_tax, "per_unit": landed / qty if qty else 0}
    goods = qty * float(line.get("unit_price") or 0)
    transport = float(line.get("transport") or 0)
    gst = goods * float(line.get("gst_pct") or 0) / 100
    landed = goods + transport
    return {"goods": goods, "freight": transport, "duties": 0.0, "charges": 0.0, "landed": landed, "taxes": gst,
            "per_unit": landed / qty if qty else 0}


def _sourcing_totals(project_id: int) -> dict:
    """Selected lines (or, while none is selected, every line except rejected ones)."""
    lines = [l for l in _sourcing_lines(project_id) if l.get("status") != "Not selected"]
    selected = [l for l in lines if l.get("status") == "Selected"] or lines
    figures = [(_landed(l), l) for l in selected]
    weeks = [float(l.get("lead_weeks") or 0) for l in selected]
    return {
        "lines": len(selected),
        "local": sum(f["landed"] for f, l in figures if l.get("origin") != "Import"),
        "import": sum(f["landed"] for f, l in figures if l.get("origin") == "Import"),
        "landed": sum(f["landed"] for f, _ in figures),
        "taxes": sum(f["taxes"] for f, _ in figures),
        "lead_weeks": max(weeks, default=0),
    }


def _last_fx(currency: str) -> float:
    rates = [l["fx_rate"] for l in _data().get("sourcing", [])
             if l.get("currency") == currency and l.get("fx_rate")]
    return float(rates[-1]) if rates else 0.0


@st.dialog("Sourcing line", width="large")
def _sourcing_dialog(project_id: int, line_id: str | None) -> None:
    lines = _data().setdefault("sourcing", [])
    line = next((l for l in lines if l["id"] == line_id), None) or {}
    group = f"sourcing_{project_id}_{line_id or 'new'}"
    k = lambda name: f"{group}_{name}_{_form_version(group)}"
    get = lambda name, default=None: line.get(name, default)

    cols = st.columns([3, 1, 1])
    item = cols[0].text_input("Item / material", value=get("item", ""), key=k("item"),
                              placeholder="e.g. PLC CPU S7-1500, VFD 37 kW, MCC panel").strip()
    qty = cols[1].number_input("Quantity", min_value=0.0, value=float(get("qty", 1.0)), step=1.0, key=k("qty"))
    units = _with_current(_UNITS, get("unit"))
    unit = cols[2].selectbox("Unit", units, index=_index_of(units, get("unit"), 0), accept_new_options=True,
                             key=k("unit"))
    cols = st.columns([2, 1, 1.4])
    vendor = cols[0].text_input("Vendor / supplier", value=get("vendor", ""), key=k("vendor")).strip()
    origin = cols[1].segmented_control("Source", _ORIGINS, default=get("origin", "Local"), key=k("origin"),
                                       required=True)
    status = cols[2].selectbox("Status", _SOURCING_STATUS,
                               index=_index_of(_SOURCING_STATUS, get("status"), 1), key=k("status"))
    values = {}
    if origin == "Import":
        st.markdown("**Supplier price** :gray[· duty is charged on the CIF value]")
        cols = st.columns(4)
        values["country"] = cols[0].text_input("Country of origin", value=get("country", ""), key=k("country")).strip()
        currencies = _with_current(_CURRENCIES, get("currency"))
        currency = cols[1].selectbox("Currency", currencies, index=_index_of(currencies, get("currency"), 0),
                                     accept_new_options=True, key=k("currency"))
        values["currency"] = currency
        values["fx_rate"] = cols[2].number_input(f"Exchange rate (PKR per {currency})", min_value=0.0,
                                                 value=float(get("fx_rate") or _last_fx(currency)), step=0.5,
                                                 key=k(f"fx_{currency}"))
        values["unit_price"] = cols[3].number_input(f"Unit price ({currency})", min_value=0.0,
                                                    value=float(get("unit_price", 0.0)), step=10.0, key=k("price_fx"))
        st.markdown("**Freight & insurance**")
        cols = st.columns(4)
        incoterm = cols[0].selectbox("Incoterm", _INCOTERMS, index=_index_of(_INCOTERMS, get("incoterm"), 2),
                                     key=k("incoterm"), help="EXW / FCA / FOB: we pay the main freight. "
                                     "CFR / CIF / CPT / CIP / DAP / DDP: the supplier's price includes it.")
        values["incoterm"] = incoterm
        values["freight_mode"] = cols[1].selectbox("Freight mode", _FREIGHT_MODES,
                                                   index=_index_of(_FREIGHT_MODES, get("freight_mode"), 0),
                                                   key=k("mode"))
        values["freight"] = cols[2].number_input(f"Freight cost ({currency})", min_value=0.0,
                                                 value=0.0 if incoterm in _FREIGHT_INCLUDED else float(get("freight", 0.0)),
                                                 step=10.0, key=k(f"freight_{incoterm in _FREIGHT_INCLUDED}"),
                                                 disabled=incoterm in _FREIGHT_INCLUDED,
                                                 help="Forwarder's quote. Included in the price for this Incoterm."
                                                 if incoterm in _FREIGHT_INCLUDED else "Forwarder's quote")
        values["insurance_pct"] = cols[3].number_input("Marine insurance (% of value)", min_value=0.0,
                                                       value=float(get("insurance_pct", _IMPORT_DEFAULTS["insurance_pct"])),
                                                       step=0.1, key=k("ins"))
        st.markdown("**Customs** :gray[· rates depend on the HS code: check the current FBR tariff]")
        cols = st.columns(4)
        values["hs_code"] = cols[0].text_input("HS code", value=get("hs_code", ""), key=k("hs")).strip()
        for col, (name, label) in zip(cols[1:], [("cd_pct", "Customs duty %"), ("acd_pct", "Additional CD %"),
                                                 ("rd_pct", "Regulatory duty %")]):
            values[name] = col.number_input(label, min_value=0.0, value=float(get(name, _IMPORT_DEFAULTS[name])),
                                            step=1.0, key=k(name))
        cols = st.columns(4)
        for col, (name, label) in zip(cols, [("st_pct", "Sales tax % (adjustable)"),
                                             ("ast_pct", "Additional sales tax %"),
                                             ("it_pct", "Withholding income tax %")]):
            values[name] = col.number_input(label, min_value=0.0, value=float(get(name, _IMPORT_DEFAULTS[name])),
                                            step=0.5, key=k(name))
        st.markdown("**Clearing & delivery to site (PKR)**")
        cols = st.columns(3)
        for col, (name, label) in zip(cols, [("clearing", "Clearing & forwarding agent"),
                                             ("port", "Port / terminal / demurrage"),
                                             ("inland", "Inland transport to site")]):
            values[name] = col.number_input(label, min_value=0.0, value=float(get(name, 0.0)), step=1000.0,
                                            format="%.0f", key=k(name))
    else:
        cols = st.columns(3)
        values["unit_price"] = cols[0].number_input("Unit price without GST (PKR)", min_value=0.0,
                                                    value=float(get("unit_price", 0.0)), step=100.0, format="%.0f",
                                                    key=k("price_pkr"))
        values["gst_pct"] = cols[1].number_input("GST % (adjustable)", min_value=0.0,
                                                 value=float(get("gst_pct", _GST_RATE)), step=1.0, key=k("gst"))
        values["transport"] = cols[2].number_input("Delivery / transport (PKR)", min_value=0.0,
                                                   value=float(get("transport", 0.0)), step=1000.0, format="%.0f",
                                                   key=k("transport"))
    cols = st.columns([1, 1, 1, 2])
    lead = cols[0].number_input("Lead time (weeks)", min_value=0.0, value=float(get("lead_weeks", 0.0)), step=1.0,
                                key=k("lead"), help="From order to delivery at site, incl. shipping and clearance")
    quote_ref = cols[1].text_input("Quotation ref.", value=get("quote_ref", ""), key=k("ref")).strip()
    quote_date = cols[2].date_input("Quotation date", value=get("quote_date"), format="DD/MM/YYYY", key=k("qdate"))
    notes = cols[3].text_input("Notes", value=get("notes", ""), key=k("notes")).strip()

    draft = {"project_id": project_id, "item": item, "qty": qty, "unit": unit or "Nos", "vendor": vendor,
             "origin": origin, "status": status, "lead_weeks": lead, "quote_ref": quote_ref, "quote_date": quote_date,
             "notes": notes, **values}
    f = _landed(draft)
    with st.container(border=True):
        cols = st.columns(4)
        cols[0].metric("Goods value", _money(f["goods"]))
        cols[1].metric("Freight & insurance" if origin == "Import" else "Transport", _money(f["freight"]))
        cols[2].metric("Duties & charges", _money(f["duties"] + f["charges"]))
        cols[3].metric("Landed cost", _money(f["landed"]),
                       f"{_money(f['per_unit'])} per {unit or 'unit'}" if qty else None, delta_color="off",
                       delta_arrow="off")
        st.caption(f"Plus **{_money(f['taxes'])}** {'sales tax / income tax at import' if origin == 'Import' else 'GST'}"
                   " (paid, but adjustable, so not part of the cost).")
    with st.container(horizontal=True):
        if st.button("Save line", type="primary", icon=":material/save:", key=k("save")):
            if not item or qty <= 0:
                st.error("Enter the item and a quantity above zero.")
                return
            if origin == "Import" and not values.get("fx_rate"):
                st.error("Enter the exchange rate.")
                return
            if line:
                author = line.get("created_by")
                line.clear()
                line.update(id=line_id, **draft)
                if author:
                    line["created_by"] = author
            else:
                lines.append({"id": uuid.uuid4().hex, **draft})
            _reset_form(group)
            _notify(f"Sourcing · {item} · {origin} · landed {_money(f['landed'])}")
        if line and st.button("Delete line", icon=":material/delete:", key=k("delete")):
            lines.remove(line)
            _reset_form(group)
            _notify(f"Sourcing line deleted · {item}")


def _sourcing_panel(project: dict) -> None:
    pid = project["id"]
    lines = _sourcing_lines(pid)
    totals = _sourcing_totals(pid)
    if lines:
        cols = st.columns(4)
        cols[0].metric("Landed cost", _money(totals["landed"]), help="Selected lines, or all quoted lines while "
                       "none is selected. Excludes rejected quotations.")
        cols[1].metric("Local", _money(totals["local"]))
        cols[2].metric("Import", _money(totals["import"]))
        cols[3].metric("Longest lead time", f"{totals['lead_weeks']:g} weeks" if totals["lead_weeks"] else "—")
        for line in lines:
            f = _landed(line)
            with st.container(border=True, horizontal=True, vertical_alignment="center"):
                with st.container(width="stretch"):
                    origin = (f":violet-badge[:material/flight: Import · {line.get('country') or line.get('currency')}]"
                              if line.get("origin") == "Import" else ":blue-badge[:material/local_shipping: Local]")
                    badge = _SOURCING_BADGES.get(line.get("status"), "gray")
                    st.markdown(f"**{line['item']}** · {line['qty']:g} {line['unit']} · {origin} "
                                f":{badge}-badge[{line.get('status')}]  \n"
                                f":gray[{line.get('vendor') or 'Vendor not set'}"
                                + (" · " + " · ".join(x for x in (line.get("incoterm"), line.get("freight_mode")) if x)
                                   if line.get("origin") == "Import" else "")
                                + (f" · {line['lead_weeks']:g} weeks" if line.get("lead_weeks") else "")
                                + f"] · landed **{_money(f['landed'])}**")
                if not _can_change(line, pid):
                    st.markdown(":gray[:material/lock:]", help=_owner_note(line), width="content")
                elif st.button("", icon=":material/edit:", key=f"sourcing_edit_{line['id']}", help="Edit / delete"):
                    _sourcing_dialog(pid, line["id"])
    else:
        st.caption("No vendor quotations yet. Add each item to source: local, or imported with freight, "
                   "duties and clearing, to get its landed cost.")
    if st.button("Add sourcing line", icon=":material/add:", key=f"sourcing_add_{pid}"):
        _reset_form(f"sourcing_{pid}_new")
        _sourcing_dialog(pid, None)


# ---------------------------------------------------------------------------
# Schedule (Inquiry to PO): planned vs actual dates per stage, Gantt chart and delay
# ---------------------------------------------------------------------------
# Stored on each stage: plan_start, plan_end, start (actual start). The actual finish is the stage's own date.
# Share of the time between inquiry and bid due date that each stage usually takes (for "Fill planned dates").
_PLAN_WEIGHTS = {"inquiry": 1, "site_survey": 2, "architecture": 2, "boq": 3, "sourcing": 4, "drawings": 3,
                 "cost_sheet": 2, "margin": 1, "submission": 1}
_PO_PLAN_DAYS = 30  # expected time from submission to PO
_ON_TIME, _LATE, _PLANNED = "#257de0", "#ec4647", "#cfdff5"


def _days(value) -> date | None:
    if value is None or (not isinstance(value, (date, datetime)) and pd.isna(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    return value.date() if isinstance(value, datetime) else value


def _stage_delay(project_id: int, key: str) -> int | None:
    """Days past the planned finish: finished late, or still open after it. None without a plan."""
    record = _lifecycle(project_id).get(key, {})
    plan_end = _days(record.get("plan_end"))
    if plan_end is None:
        return None
    status = record.get("status", "Not started")
    if status == "Not applicable":
        return 0
    if status in _CLOSED:
        finish = _days(record.get("date")) or plan_end
    else:
        finish = max(date.today(), plan_end)
    return max(0, (finish - plan_end).days)


def _schedule_delay(project_id: int) -> tuple[int | None, str]:
    """Where the lead stands against its plan: the delay of the stage it is on now (or the last one closed)."""
    if _declined(project_id) or _po_status(project_id) == "Lost":
        return None, ""
    keys = _PHASE_1
    current = next((k for k in keys if _stage_status(project_id, k) not in _CLOSED), None)
    reached = keys[:keys.index(current) + 1] if current else keys
    planned = [k for k in reached if _lifecycle(project_id).get(k, {}).get("plan_end")]
    if not planned:
        return None, ""
    key = planned[-1]
    return _stage_delay(project_id, key), _STAGE_TITLES[key]


def _schedule_frame(project_id: int) -> pd.DataFrame:
    rows = []
    for key in _PHASE_1:
        record = _lifecycle(project_id).get(key, {})
        rows.append({
            "key": key, "Stage": _STAGE_TITLES[key], "Status": record.get("status", "Not started"),
            "Planned start": _days(record.get("plan_start")), "Planned finish": _days(record.get("plan_end")),
            "Actual start": _days(record.get("start")), "Actual finish": _days(record.get("date")),
            "Delay (days)": _stage_delay(project_id, key),
        })
    return pd.DataFrame(rows)


def _gantt_chart(project_id: int):
    frame = _schedule_frame(project_id)
    order = list(frame["Stage"])
    today = date.today()
    bars = []
    for row in frame.to_dict("records"):
        plan_start, plan_end = row["Planned start"], row["Planned finish"]
        delay = None if pd.isna(row["Delay (days)"]) else int(row["Delay (days)"])
        if plan_start and plan_end:
            bars.append({"Stage": row["Stage"], "Bar": "Planned", "From": plan_start,
                         "To": plan_end + pd.Timedelta(days=1), "Delay": delay})
        finished = row["Status"] in _CLOSED and row["Actual finish"]
        end = row["Actual finish"] if finished else (today if row["Status"] == "In progress" else None)
        start = row["Actual start"] or (plan_start if row["Status"] == "In progress" or finished else None) or end
        if start and end:
            bars.append({"Stage": row["Stage"], "Bar": "Actual · late" if delay else "Actual · on time",
                         "From": min(start, end), "To": end + pd.Timedelta(days=1), "Delay": delay})
    if not bars:
        return None
    data = pd.DataFrame(bars)
    data["From"], data["To"] = pd.to_datetime(data["From"]), pd.to_datetime(data["To"])
    y = alt.Y("Stage:N", sort=order, title=None, axis=alt.Axis(labelLimit=180))
    x = alt.X("From:T", title=None, axis=alt.Axis(format="%d %b", labelAngle=0, tickCount="week"))
    tip = [alt.Tooltip("Stage:N"), alt.Tooltip("Bar:N", title="Bar"), alt.Tooltip("From:T", format="%d %b %Y"),
           alt.Tooltip("To:T", format="%d %b %Y", title="Until"), alt.Tooltip("Delay:Q", title="Delay (days)")]
    planned = alt.Chart(data[data["Bar"] == "Planned"]).mark_bar(height=16, cornerRadius=3, color=_PLANNED).encode(
        y=y, x=x, x2="To:T", tooltip=tip)
    actual = alt.Chart(data[data["Bar"] != "Planned"]).mark_bar(height=7, cornerRadius=3).encode(
        y=y, x=x, x2="To:T", tooltip=tip,
        color=alt.Color("Bar:N", scale=alt.Scale(domain=["Actual · on time", "Actual · late"], range=[_ON_TIME, _LATE]),
                        legend=alt.Legend(orient="top", title=None)))
    late = data[(data["Bar"] != "Planned") & (data["Delay"].fillna(0) > 0)]
    labels = alt.Chart(late).mark_text(align="left", dx=4, fontSize=11, color=_LATE).encode(
        y=y, x="To:T", text=alt.Text("label:N")).transform_calculate(label="'+' + datum.Delay + ' d'")
    rule = alt.Chart(pd.DataFrame({"t": [pd.Timestamp(today)]})).mark_rule(strokeDash=[4, 3], color=_INK_2).encode(
        x="t:T", tooltip=[alt.Tooltip("t:T", title="Today", format="%d %b %Y")])
    return _style((planned + actual + labels + rule).properties(height=alt.Step(26)))


def _fill_plan(project_id: int) -> int:
    """Planned dates for empty stages: spread from the inquiry date to the bid due date by usual effort."""
    inquiry = _stage(project_id, "inquiry")
    start = _days(inquiry.get("date")) or date.today()
    due = _bid_due(project_id)
    if not due or due <= start:
        return 0
    span = (due - start).days
    total = sum(_PLAN_WEIGHTS.values())
    filled, cursor, used = 0, start, 0
    for key, weight in _PLAN_WEIGHTS.items():
        used += weight
        end = start + pd.Timedelta(days=round(span * used / total)).to_pytimedelta()
        record = _stage(project_id, key)
        if not record.get("plan_start") and not record.get("plan_end"):
            record["plan_start"], record["plan_end"] = cursor, max(end, cursor)
            filled += 1
        cursor = max(end, cursor)
    po = _stage(project_id, "po")
    if not po.get("plan_start") and not po.get("plan_end"):
        po["plan_start"], po["plan_end"] = due, due + pd.Timedelta(days=_PO_PLAN_DAYS).to_pytimedelta()
        filled += 1
    return filled


def _schedule_panel(project: dict) -> None:
    pid = project["id"]
    chart = _gantt_chart(pid)
    delay, stage = _schedule_delay(pid)
    if delay:
        st.error(f"**{delay} days behind schedule** at {stage}.", icon=":material/schedule:")
    elif delay == 0:
        st.success(f"On schedule · {stage}", icon=":material/check_circle:")
    if chart is not None:
        st.caption(":blue-background[&nbsp;&nbsp;&nbsp;&nbsp;] wide light bars: **planned** · thin bars: **actual** "
                   "(red when finished late, or still open past the plan) · dashed line: today")
        st.altair_chart(chart, width="stretch")
    else:
        st.caption("Enter planned dates below to see the Gantt chart. **Fill planned dates** spreads the stages "
                   "between the inquiry date and the bid due date.")
    frame = _schedule_frame(pid)
    edited = st.data_editor(
        frame.drop(columns="key"), hide_index=True, width="stretch", key=f"schedule_{pid}_{_form_version(f'schedule_{pid}')}",
        disabled=["Stage", "Status", "Delay (days)"],
        column_config={
            "Stage": st.column_config.TextColumn(width=170),
            **{c: st.column_config.DateColumn(c, format="DD MMM YYYY") for c in
               ("Planned start", "Planned finish", "Actual start", "Actual finish")},
            "Delay (days)": st.column_config.NumberColumn(format="%d"),
        })
    st.caption("Actual finish is the stage's own date (Date received, Submission date, PO date…). "
               "Delay = days past the planned finish; a stage still open after it counts up to today.")
    with st.container(horizontal=True):
        if st.button("Save schedule", type="primary", icon=":material/save:", key=f"schedule_save_{pid}"):
            for key, (_, row) in zip(frame["key"], edited.iterrows()):
                record = _stage(pid, key)
                record["plan_start"], record["plan_end"] = _days(row["Planned start"]), _days(row["Planned finish"])
                record["start"], record["date"] = _days(row["Actual start"]), _days(row["Actual finish"])
            _reset_form(f"schedule_{pid}")
            _notify(f"{project['project']} · schedule saved")
        if st.button("Fill planned dates", icon=":material/auto_fix_high:", key=f"schedule_fill_{pid}",
                     help="Spread the empty stages between the inquiry date and the bid due date (PO: "
                          f"{_PO_PLAN_DAYS} days after). Dates already planned are kept.",
                     disabled=not _bid_due(pid)):
            filled = _fill_plan(pid)
            _reset_form(f"schedule_{pid}")
            _notify(f"{project['project']} · planned dates filled for {filled} stage(s)")
    if not _bid_due(pid):
        st.caption("Set the **Bid due date** on the Leads page to use **Fill planned dates**.")


# ---------------------------------------------------------------------------
# Project report (PDF)
# ---------------------------------------------------------------------------

def project_report_data(project: dict) -> dict:
    """Everything the PDF shows, as plain values (see report.py)."""
    pid = project["id"]
    life = _lifecycle(pid)
    inquiry, po = life.get("inquiry", {}), life.get("po", {})
    delivery = _delivery_date(project.get("target_delivery"))
    delay, late_stage = _schedule_delay(pid)
    fmt = lambda d: d.strftime("%d %b %Y") if d else ""  # noqa: E731

    schedule = []
    for row in _schedule_frame(pid).to_dict("records"):
        finished = row["Status"] in _CLOSED and row["Actual finish"]
        end = row["Actual finish"] if finished else (date.today() if row["Status"] == "In progress" else None)
        start = row["Actual start"] or (row["Planned start"] if row["Status"] == "In progress" or finished else None) or end
        stage_delay = None if pd.isna(row["Delay (days)"]) else int(row["Delay (days)"])
        schedule.append({"stage": row["Stage"], "status": row["Status"], "plan_start": row["Planned start"],
                         "plan_end": row["Planned finish"], "actual_start": start, "actual_end": end,
                         "actual_end_saved": row["Actual finish"], "delay": stage_delay})
    if not any(r["plan_end"] for r in schedule):
        schedule = []

    cost = float(life.get("cost_sheet", {}).get("total_cost") or 0)
    margin = float(life.get("margin", {}).get("margin_pct") or 0)
    totals = _sourcing_totals(pid)
    commercial = [("BOQ total", _money(_boq_total(pid)) if _boq_total(pid) else ""),
                  ("Landed cost (sourcing)", _money(totals["landed"]) if totals["landed"] else ""),
                  ("Cost without GST", _money(cost) if cost else ""),
                  ("Profit margin", f"{margin:g}%" if margin else ""),
                  ("Quoted without GST", _money(_quoted_cost(pid)) if _quoted_cost(pid) else ""),
                  ("Quoted with GST", _money(_quoted_with_gst(pid)) if _quoted_with_gst(pid) else ""),
                  ("PO status", _po_status(pid)), ("PO number", po.get("po_number", "")),
                  ("PO value", _money(po["po_value"]) if po.get("po_value") else ""),
                  ("Spent so far", _money(_actual_cost(pid)) if _actual_cost(pid) else "")]
    if not any(v for k, v in commercial if k != "PO status"):
        commercial = []

    sourcing = []
    for line in _sourcing_lines(pid):
        terms = (" ".join(x for x in (line.get("incoterm"), line.get("freight_mode")) if x)
                 if line.get("origin") == "Import" else "")
        source = (" · ".join(x for x in ("Import", line.get("country") or line.get("currency")) if x)
                  if line.get("origin") == "Import" else "Local")
        sourcing.append([line["item"], f"{line['qty']:g} {line['unit']}", line.get("vendor", ""), source, terms,
                         f"{line['lead_weeks']:g} wk" if line.get("lead_weeks") else "", line.get("status", ""),
                         f"{_landed(line)['landed']:,.0f}"])
    sourcing_totals = [("Landed cost", _money(totals["landed"])), ("Local", _money(totals["local"])),
                       ("Import", _money(totals["import"])),
                       ("Longest lead time", f"{totals['lead_weeks']:g} weeks" if totals["lead_weeks"] else "-")]

    feedback_fields = ["feedback_date", "feedback_from", "feedback_type", "competitor", "competitor_price",
                       "feedback", "next_follow_up", "loss_reason", "delay_reason", "delay_note"]
    po_specs = {spec[0]: spec for spec in next(s for s in _LIFECYCLE if s[0] == "po")[4]}
    feedback = [(po_specs[name][1], _stage_value_text(po_specs[name], po[name])) for name in feedback_fields
                if name in po_specs and po.get(name) not in (None, "", 0, 0.0, _NONE)]
    feedback_log = [[fmt(_days(e.get("feedback_date"))), e.get("feedback_from") or "",
                     _PO_SHOWN.get(e.get("status"), e.get("status") or ""), _reason(e.get("feedback_type")) or "",
                     e.get("feedback") or "", fmt(_days(e.get("next_follow_up")))] for e in _feedback_log(po)]

    stages = []
    for number, (key, title, date_label, person_label, fields) in enumerate(_LIFECYCLE, start=1):
        record = life.get(key, {})
        items = []
        if record.get("date"):
            items.append((date_label, fmt(_days(record["date"]))))
        if record.get("person"):
            items.append((person_label, record["person"]))
        for spec in fields:
            value = record.get(spec[0])
            if value not in (None, "", 0, 0.0, _NONE) and spec[0] not in feedback_fields:
                items.append((spec[1], _stage_value_text(spec, value)))
        if key in _VISIT_STAGES:
            visits = _phase_visits(pid, _VISIT_STAGES[key])
            if visits:
                items.append(("Visits", f"{len(visits)} recorded"))
        if record.get("notes"):
            items.append(("Notes", record["notes"]))
        if record.get("attachments"):
            items.append(("Files", f"{len(record['attachments'])} attached"))
        stages.append({"number": number, "title": title, "status": _stage_status(pid, key), "items": items})

    tests = []
    for kind, (short, name, *_rest) in _TESTS.items():
        t = _test(pid, kind)
        if not t:
            continue
        tests.append({"title": f"{short} · {name}", "items": [
            (label, value) for label, value in [
                ("Result", t.get("result") or "Not planned"), ("Planned", fmt(_days(t.get("planned")))),
                ("Actual", fmt(_days(t.get("actual")))), ("Location", t.get("location", "")),
                ("Procedure / ITP", t.get("procedure", "")), ("Our team", t.get("our_team", "")),
                ("Client witness", t.get("witness", "")), ("Third-party inspector", t.get("inspector", "")),
                ("Certificate", (f"Signed by {t.get('signed_by') or '-'} on {fmt(_days(t.get('signed_on')))}"
                                 if t.get("signed") else "Not signed yet")),
                ("Remarks", t.get("remarks", ""))] if value not in ("", None, "-")],
            "punch": [[p.get("item", ""), p.get("responsible", ""), fmt(_days(p.get("target"))), p.get("status", ""),
                       fmt(_days(p.get("closed_on")))] for p in t.get("punch", [])]})
    handover_rec = life.get("delivery", {})
    client_fb = handover_rec.get("client_feedback") or {}
    handover = [(label, value) for label, value in [
        ("Handover date", fmt(_days(handover_rec.get("date")))), ("Client acceptance", handover_rec.get("acceptance", "")),
        ("DC no.", handover_rec.get("dc_number", "")), ("Received by", handover_rec.get("received_by", "")),
        ("Signed confirmation", "Received" if handover_rec.get("confirmation_signed") else ""),
        ("Warranty until", fmt(_days(handover_rec.get("warranty_until")))),
        ("Client rating", f"{_average_rating(client_fb):g} / 5" if _average_rating(client_fb) else ""),
        ("Recommends us", client_fb.get("recommend") or ""),
        *[(c, f"{(client_fb.get('ratings') or {}).get(c)} / 5") for c in _FEEDBACK_CRITERIA
          if (client_fb.get("ratings") or {}).get(c)],
        ("What we did well", client_fb.get("good", "")), ("What we can improve", client_fb.get("improve", ""))]
        if value not in ("", None, "-")]
    deliveries = [[fmt(r.get("date")), r["activity"], r["result"], r.get("done_by", ""), r.get("description", "")]
                  for r in sorted(_deliveries(pid), key=lambda r: r.get("date") or date.min)]
    documents = [[f["name"], "Lead documents", fmt(f.get("uploaded")), f.get("by", "")]
                 for f in project.get("documents") or []]
    for key, title, *_ in _LIFECYCLE:
        documents += [[f["name"], title, fmt(f.get("uploaded")), f.get("by", "")]
                      for f in life.get(key, {}).get("attachments", [])]

    status = _lead_status(pid)
    if delay:
        delay_note = f"{delay} days behind schedule at {late_stage}."
    elif delay == 0:
        delay_note = f"On schedule · {late_stage}."
    else:
        delay_note = ""
    return {
        "project": project["project"], "customer": project["customer"], "status": status,
        "generated": date.today().strftime("%d %b %Y"), "user": _current_user(),
        "summary": [("Inquiry reference", inquiry.get("reference", "")), ("Nature of inquiry", project.get("nature", "")),
                    ("Lead by", project.get("lead_by", "")), ("Team lead", project.get("assigned_to") or "Not assigned"),
                    ("Stage", project["stage"]), ("Progress", f"{project['progress']}%"),
                    ("Health", project["health"]), ("Inquiry received", fmt(_days(inquiry.get("date")))),
                    ("Bid due date", fmt(_bid_due(pid))),
                    ("Delivery date", (fmt(delivery) if _delivery_confirmed(project)
                                       else "Not confirmed" + (f" (tentative {fmt(delivery)})" if delivery else ""))),
                    ("Customer contact", inquiry.get("source", "")), ("Received via", inquiry.get("channel", ""))],
        "delay_days": delay, "delay_note": delay_note, "schedule": schedule, "commercial": commercial,
        "sourcing": sourcing, "sourcing_totals": sourcing_totals, "feedback": feedback, "stages": stages,
        "deliveries": deliveries, "documents": documents, "feedback_log": feedback_log,
        "tests": tests, "handover": handover,
    }


def _report_pdf(project_id: int) -> bytes:
    import report  # fpdf2: loaded only when a report is downloaded
    project = next(r for r in _saved_projects() if r["id"] == project_id)
    return report.build_pdf(project_report_data(project))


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
        for file in item.get("attachments", []):
            if file.get("id"):
                db.delete_attachment(file["id"])
        st.session_state.projectflow_notice = f"Design item deleted · {item['name']}"
        _save_changes()


def _design() -> None:
    st.title("Design & reviews")
    st.write("Each project can have several design items: mechanical structures, electrical panels, "
             "control systems and more. Attach drawings to each one; their parts go into the BOQ.")
    project = _select_project("design_project")
    if project is None:
        return
    pid = project["id"]
    disciplines = _merged_options(_DISCIPLINES, {item["discipline"] for item in _data()["design_items"]})

    items = _design_items(pid)
    st.subheader(f"Design items ({len(items)})")
    if not items:
        st.info("No design items for this project yet.")
    for item in items:
        lines = [line for line in _data()["boq"] if line.get("design_item_id") == item["id"]]
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                with st.container(width="stretch"):
                    st.markdown(f"**{item['name']}** · {item['discipline']} · :blue-badge[{item['status']}]")
                if not _can_change(item, pid):
                    st.markdown(":gray[:material/lock:]", help=_owner_note(item), width="content")
                else:
                    if st.button("Edit", icon=":material/edit:", key=f"design_edit_{item['id']}"):
                        _edit_design_item(item["id"])
                    with st.popover("Delete", icon=":material/delete:", key=f"design_delete_{item['id']}"):
                        st.write(f"Delete **{item['name']}** and its drawings? This can't be undone.")
                        st.button("Yes, delete", type="primary", icon=":material/delete:",
                                  key=f"design_confirm_{item['id']}", on_click=_delete_design_item,
                                  args=(item["id"],))
            details = [f"Lead: **{item['lead']}**"]
            if item["revision"]:
                details.append(f"Drawing / rev: **{item['revision']}**")
            details.append(f"BOQ lines: **{len(lines)}** ({_money(sum(l['qty'] * l['rate'] for l in lines))})")
            st.caption(" · ".join(details))
            if item["description"]:
                st.write(item["description"])
            _attachment_list(item["attachments"], f"design_{item['id']}")

    form = f"design_item_{pid}"
    adding = st.session_state.setdefault("projectflow_adding_design", set())
    if pid not in adding:
        st.button("Add a design item", icon=":material/add:", type="primary", key=f"{form}_open",
                  on_click=adding.add, args=(pid,))
        return
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**New design item**")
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
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save design item", type="primary", icon=":material/save:")
            closed = st.form_submit_button("Close", icon=":material/close:")
    if closed:
        adding.discard(pid)
        _reset_form(form)
        st.rerun()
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
            adding.discard(pid)
            _reset_form(form)
            _notify(f"{project['project']} · design item added · {name}")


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
        _save_changes()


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

    entered = float(_lifecycle(pid).get("boq", {}).get("boq_total") or 0)
    if lines:  # BOQ entered line by line
        metrics = st.columns(3)
        metrics[0].metric("BOQ lines", str(len(lines)))
        metrics[1].metric("BOQ total", _money(_boq_total(pid)),
                          f"lines add up to {_money(_boq_lines_total(pid))}" if entered else None, delta_color="off")
        metrics[2].metric("BOQ approved by", approver or "Not yet")
    else:  # usual case: the BOQ is an uploaded PDF / Excel file
        metrics = st.columns(2)
        metrics[0].metric("BOQ total", _money(_boq_total(pid)))
        metrics[1].metric("BOQ approved by", approver or "Not yet")
    if not approver:
        st.caption("Record who approved the BOQ in the **Project Tracker** (stage 4, BOQ → Approved by).")

    record = _stage(pid, "boq")
    files = record.setdefault("attachments", [])
    if files:
        st.subheader(f"BOQ files ({len(files)})")
        _attachment_list(files, f"stage_{pid}_boq")
    if lines:
        st.subheader(f"BOQ lines ({len(lines)})")
        widths = [3, 2.2, 1, 0.8, 1.3, 1.4, 0.5, 0.5]
        header = st.columns(widths, vertical_alignment="bottom")
        for col, label in zip(header, ["Item", "Category / design item", "Qty", "Unit", "Rate", "Amount"]):
            col.caption(label)
        for line in lines:
            cols = st.columns(widths, vertical_alignment="center")
            item = items.get(line.get("design_item_id"))
            cols[0].markdown(f"**{line['description']}**" + (f"  \n{line['make']}" if line["make"] else ""))
            cols[1].caption(f"{line['category']}" + (f" · {item['name']}" if item else ""))
            cols[2].write(f"{line['qty']:g}")
            cols[3].write(line["unit"])
            cols[4].write(_money(line["rate"]))
            cols[5].write(f"**{_money(line['qty'] * line['rate'])}**")
            if not _can_change(line, line.get("project_id")):
                cols[6].markdown(":gray[:material/lock:]", help=_owner_note(line))
                continue
            if cols[6].button("", icon=":material/edit:", help="Edit this line", type="tertiary",
                              key=f"boq_edit_{line['id']}"):
                _edit_boq_line(line["id"])
            with cols[7].popover("", icon=":material/delete:", help="Delete this line", type="tertiary",
                                 key=f"boq_delete_{line['id']}"):
                st.write(f"Delete **{line['description']}**?")
                st.button("Yes, delete", type="primary", icon=":material/delete:", key=f"boq_confirm_{line['id']}",
                          on_click=_delete_boq_line, args=(line["id"],))
    if not files and not lines:
        st.info("No BOQ yet. Upload the BOQ file (PDF / Excel) or add BOQ lines.")

    if files and not lines:
        _boq_total_form(project, record)

    open_forms = st.session_state.setdefault("projectflow_boq_open", {})
    current = open_forms.get(pid)
    if current is None:
        with st.container(horizontal=True):
            if not files:
                st.button("Add BOQ line", icon=":material/add:", type="primary", key=f"boq_open_line_{pid}",
                          on_click=open_forms.__setitem__, args=(pid, "line"))
            st.button("Upload BOQ file", icon=":material/upload:", key=f"boq_open_files_{pid}",
                      on_click=open_forms.__setitem__, args=(pid, "files"))
        return
    if current == "line" and not files:
        _boq_line_form(project, items, open_forms)
    else:
        _boq_files_form(project, record, open_forms)


def _boq_total_form(project: dict, record: dict) -> None:
    """The BOQ total typed from the uploaded file: shown as a saved entry, with Edit to change it."""
    pid = project["id"]
    form = f"boq_total_{pid}"
    editing = st.session_state.setdefault("projectflow_boq_total_editing", set())
    saved_total = float(record.get("boq_total") or 0)
    if saved_total and pid not in editing:
        with st.container(border=True, horizontal=True, vertical_alignment="center"):
            with st.container(width="stretch"):
                st.markdown(f":material/check_circle: **BOQ total (from the uploaded file) · {_money(saved_total)}**")
            st.button("Edit", icon=":material/edit:", key=f"{form}_edit", on_click=editing.add, args=(pid,))
        return
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**BOQ total from the uploaded file**")
        cols = st.columns([3, 1.4], vertical_alignment="bottom")
        total = cols[0].number_input("BOQ total (PKR)", min_value=0.0, step=10000.0, format="%.0f",
                                     value=saved_total, key=f"{form}_value_{version}")
        with cols[1].container(horizontal=True):
            saved = st.form_submit_button("Save total", type="primary", icon=":material/save:")
            cancelled = st.form_submit_button("Cancel", icon=":material/close:") if saved_total else False
    if cancelled:
        editing.discard(pid)
        _reset_form(form)
        st.rerun()
    if saved:
        if total <= 0:
            st.error("Enter the BOQ total from the file.")
            return
        record["boq_total"] = total
        editing.discard(pid)
        _reset_form(form)
        _notify(f"{project['project']} · BOQ total saved · {_money(total)}")


def _boq_line_form(project: dict, items: dict, open_forms: dict) -> None:
    pid = project["id"]
    form = f"boq_line_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**New BOQ line**")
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
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save line", type="primary", icon=":material/save:")
            closed = st.form_submit_button("Close", icon=":material/close:")
    if closed:
        open_forms.pop(pid, None)
        _reset_form(form)
        st.rerun()
    if submitted:
        if not description or qty <= 0:
            st.error("Enter the item description and a quantity above zero.")
            return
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
        open_forms.pop(pid, None)
        _reset_form(form)
        _notify(f"{project['project']} · BOQ line added · {description}")


def _boq_files_form(project: dict, record: dict, open_forms: dict) -> None:
    pid = project["id"]
    form = f"boq_files_{pid}"
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**Upload BOQ file**")
        uploads = st.file_uploader("BOQ files from PC (PDF, Excel…)", accept_multiple_files=True,
                                   key=f"{form}_files_{version}")
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save files", type="primary", icon=":material/save:")
            closed = st.form_submit_button("Close", icon=":material/close:")
    if closed:
        open_forms.pop(pid, None)
        _reset_form(form)
        st.rerun()
    if submitted:
        if not uploads:
            st.error("Choose at least one file to upload.")
            return
        record.setdefault("attachments", []).extend(_files_from_upload(uploads))
        open_forms.pop(pid, None)
        _reset_form(form)
        _notify(f"{project['project']} · BOQ files uploaded ({len(uploads)})")


_DELIVERY_ACTIVITIES = ["Delivery / dispatch", "Installation", "Testing", "Factory acceptance test (FAT)",
                        "Site acceptance test (SAT)", "Commissioning", "Training", "Handover"]
_DELIVERY_RESULTS = ["Planned", "In progress", "Completed / passed", "Issues found", "Accepted by client", "Rejected"]
_DELIVERY_BADGES = {"Planned": "gray", "In progress": "blue", "Completed / passed": "green", "Issues found": "orange",
                    "Accepted by client": "green", "Rejected": "red"}


def _deliveries(project_id: int) -> list[dict]:
    return [row for row in _data()["deliveries"] if row.get("project_id") == project_id]


def _delete_delivery(entry_id: str) -> None:
    rows = _data()["deliveries"]
    row = next((r for r in rows if r["id"] == entry_id), None)
    if row is None:
        return
    rows.remove(row)
    for file in row.get("attachments", []):
        if file.get("id"):
            db.delete_attachment(file["id"])
    st.session_state.projectflow_notice = f"Delivery / testing entry deleted · {row['activity']}"
    _save_changes()


def _delivery_fields(row: dict, key: str) -> dict:
    """The fields of a delivery / testing entry (used by the add form and the edit window)."""
    activities = _with_current(_merged_options(_DELIVERY_ACTIVITIES, {r["activity"] for r in _data()["deliveries"]}),
                               row.get("activity"))
    cols = st.columns(3)
    when = cols[0].date_input("Date", value=row.get("date", date.today()), format="DD/MM/YYYY", key=f"{key}_date")
    activity = cols[1].selectbox("Activity", activities, index=_index_of(activities, row.get("activity"), None),
                                 placeholder="Select or type an activity", accept_new_options=True,
                                 key=f"{key}_activity")
    result = cols[2].selectbox("Status / result", _DELIVERY_RESULTS,
                               index=_index_of(_DELIVERY_RESULTS, row.get("result", "Planned")), key=f"{key}_result")
    description = st.text_input("What was delivered / tested", value=row.get("description", ""),
                                placeholder="e.g. Trolley and camera system delivered to site", key=f"{key}_desc")
    cols = st.columns(2)
    done_by = cols[0].text_input("Done by (our team)", value=row.get("done_by", ""), key=f"{key}_by")
    client = cols[1].text_input("Received / witnessed by (client)", value=row.get("client", ""), key=f"{key}_client")
    notes = st.text_area("Notes / remarks", value=row.get("notes", ""), height=80, key=f"{key}_notes")
    return {"date": when, "activity": (activity or "").strip(), "result": result, "description": description.strip(),
            "done_by": done_by.strip(), "client": client.strip(), "notes": notes.strip()}


@st.dialog("Edit delivery / testing entry", width="large")
def _edit_delivery(entry_id: str) -> None:
    row = next(r for r in _data()["deliveries"] if r["id"] == entry_id)
    with st.form("edit_delivery"):
        values = _delivery_fields(row, f"edit_delivery_{entry_id}")
        saved = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
    st.markdown("**Reports / files**")
    _files_panel(row.setdefault("attachments", []), f"delivery_dialog_{entry_id}")
    if saved:
        if not values["activity"]:
            st.error("Select or type the activity.")
        else:
            row.update(values)
            _notify(f"Delivery / testing entry updated · {row['activity']}")


# ---------------------------------------------------------------------------
# Acceptance tests: FAT (at our workshop, before dispatch) and SAT (at site, after installation and
# commissioning). Each has its plan, witnesses, result, client sign-off, documents and a punch list.
# Stored on the project's Delivery stage: lifecycle[pid]["delivery"]["fat" | "sat"].
# ---------------------------------------------------------------------------

_TESTS = {
    "fat": ("FAT", "Factory acceptance test", "Our workshop / factory",
            "Before dispatch: the panel / system is tested at our workshop in front of the client."),
    "sat": ("SAT", "Site acceptance test", "Client site",
            "After installation and commissioning: the system is tested at site in the real process."),
}
_TEST_RESULTS = ["Not planned", "Scheduled", "In progress", "Passed", "Passed with punch points",
                 "Failed - re-test needed", "Waived by client"]
_TEST_BADGES = {"Not planned": "gray", "Scheduled": "blue", "In progress": "blue", "Passed": "green",
                "Passed with punch points": "orange", "Failed - re-test needed": "red", "Waived by client": "gray"}
_PUNCH_STATUS = ["Open", "Closed"]


def _test(pid: int, kind: str) -> dict:
    return _lifecycle(pid).get("delivery", {}).get(kind, {})


def _open_punch(pid: int, kind: str | None = None) -> int:
    kinds = [kind] if kind else list(_TESTS)
    return sum(p.get("status") != "Closed" for k in kinds for p in _test(pid, k).get("punch", []))


def _test_result(pid: int, kind: str) -> str:
    return _test(pid, kind).get("result") or "Not planned"


@st.dialog("Acceptance test", width="large")
def _test_dialog(pid: int, kind: str) -> None:
    short, name, default_place, _ = _TESTS[kind]
    test = _test(pid, kind)
    st.markdown(f"**{short} · {name}**")
    with st.form(f"test_{pid}_{kind}", border=False):
        cols = st.columns(3)
        result = cols[0].selectbox("Status / result", _TEST_RESULTS,
                                   index=_index_of(_TEST_RESULTS, test.get("result"), 0))
        planned = cols[1].date_input("Planned date", value=test.get("planned"), format="DD/MM/YYYY")
        actual = cols[2].date_input("Actual date", value=test.get("actual"), format="DD/MM/YYYY")
        cols = st.columns(2)
        place = cols[0].text_input("Location", value=test.get("location") or default_place)
        procedure = cols[1].text_input("Test procedure / ITP reference", value=test.get("procedure", ""),
                                       placeholder="e.g. FAT-PEP-001 rev 0")
        cols = st.columns(3)
        ours = cols[0].text_input("Tested by (our team)", value=test.get("our_team", ""))
        client = cols[1].text_input("Witnessed by (client)", value=test.get("witness", ""))
        third = cols[2].text_input("Third-party inspector (if any)", value=test.get("inspector", ""))
        cols = st.columns(3)
        signed = cols[0].toggle("Certificate signed by client", value=bool(test.get("signed")))
        signed_by = cols[1].text_input("Signed by", value=test.get("signed_by", ""))
        signed_on = cols[2].date_input("Signed on", value=test.get("signed_on"), format="DD/MM/YYYY")
        remarks = st.text_area("Results / remarks", value=test.get("remarks", ""), height=90,
                               placeholder="What was tested (I/O check, interlocks, SCADA screens, loop tests...) "
                                           "and the outcome")
        uploads = st.file_uploader("Attach files (test report, signed certificate, photos)",
                                   accept_multiple_files=True)
        saved = st.form_submit_button("Save", type="primary", icon=":material/save:")
    if saved:
        record = _stage(pid, "delivery").setdefault(kind, {})
        record.update(result=result, planned=planned, actual=actual, location=place.strip(),
                      procedure=procedure.strip(), our_team=ours.strip(), witness=client.strip(),
                      inspector=third.strip(), signed=signed, signed_by=signed_by.strip(), signed_on=signed_on,
                      remarks=remarks.strip(), updated_by=_me() or "")
        record.setdefault("attachments", []).extend(_files_from_upload(uploads))
        record.setdefault("punch", [])
        project = _project_row(pid) or {}
        _notify(f"{project.get('project', '')} · {short} · {result.lower()}")


def _save_punch(pid: int, kind: str, widget: str) -> None:
    frame = st.session_state.get(f"{widget}_value")
    if frame is None:
        return
    def clean(value):
        return None if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)) else value

    def day(value):
        value = clean(value)
        value = value.date() if isinstance(value, (pd.Timestamp, datetime)) else value
        return value if isinstance(value, date) else None

    items = []
    for row in frame.to_dict("records"):
        text = str(clean(row.get("Punch point")) or "").strip()
        if not text:
            continue
        status = row.get("Status") if row.get("Status") in _PUNCH_STATUS else "Open"
        closed = day(row.get("Closed on"))
        if status == "Closed" and not closed:
            closed = date.today()
        items.append({"item": text, "responsible": str(clean(row.get("Responsible")) or "").strip(),
                      "target": day(row.get("Target date")), "status": status,
                      "closed_on": closed if status == "Closed" else None})
    _stage(pid, "delivery").setdefault(kind, {})["punch"] = items
    st.session_state.projectflow_notice = f"{_TESTS[kind][0]} punch list saved · {_open_punch(pid, kind)} open."


def _punch_list(pid: int, kind: str, editable: bool) -> None:
    items = _test(pid, kind).get("punch", [])
    frame = pd.DataFrame([{"Punch point": p.get("item", ""), "Responsible": p.get("responsible", ""),
                           "Target date": p.get("target"), "Status": p.get("status", "Open"),
                           "Closed on": p.get("closed_on")} for p in items],
                         columns=["Punch point", "Responsible", "Target date", "Status", "Closed on"])
    config = {"Punch point": st.column_config.TextColumn(width="large", required=True),
              "Target date": st.column_config.DateColumn(format="DD MMM YYYY"),
              "Closed on": st.column_config.DateColumn(format="DD MMM YYYY"),
              "Status": st.column_config.SelectboxColumn(options=_PUNCH_STATUS, default="Open", required=True)}
    if not editable:
        if items:
            st.dataframe(frame, hide_index=True, width="stretch", column_config=config)
        else:
            st.caption("No punch points.")
        return
    widget = f"punch_{pid}_{kind}_{_form_version(f'punch_{pid}_{kind}')}"
    st.session_state[f"{widget}_value"] = st.data_editor(
        frame, num_rows="dynamic", hide_index=True, width="stretch", column_config=config, key=widget)
    st.button("Save punch list", icon=":material/save:", key=f"{widget}_save", on_click=_save_punch,
              args=(pid, kind, widget))


def _test_card(pid: int, kind: str) -> None:
    short, name, _, about = _TESTS[kind]
    test = _test(pid, kind)
    result = _test_result(pid, kind)
    editable = _can_edit_stage(pid, "delivery")
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{short}** · {name}  \n:{_TEST_BADGES.get(result, 'gray')}-badge[{result}]"
                        + (" :green-badge[:material/verified: Certificate signed]" if test.get("signed") else ""),
                       width="stretch")
            if editable and st.button("Edit", icon=":material/edit:", key=f"test_edit_{pid}_{kind}"):
                _test_dialog(pid, kind)
        if not test:
            st.caption(about)
        else:
            fmt = lambda d: d.strftime("%d %b %Y") if d else "—"
            facts = [("Planned", fmt(test.get("planned"))), ("Actual", fmt(test.get("actual"))),
                     ("Location", test.get("location") or "—"), ("Procedure / ITP", test.get("procedure") or "—"),
                     ("Our team", test.get("our_team") or "—"), ("Client witness", test.get("witness") or "—")]
            if test.get("inspector"):
                facts.append(("Third-party inspector", test["inspector"]))
            if test.get("signed"):
                facts.append(("Signed by", f"{test.get('signed_by') or '—'} · {fmt(test.get('signed_on'))}"))
            cols = st.columns(3)
            for i, (label, value) in enumerate(facts):
                cols[i % 3].caption(label)
                cols[i % 3].write(value)
            if test.get("remarks"):
                st.caption("Results / remarks")
                st.write(test["remarks"])
        open_count, total = _open_punch(pid, kind), len(test.get("punch", []))
        with st.expander(f"Punch list · {open_count} open of {total}", icon=":material/checklist:",
                         expanded=bool(open_count)):
            _punch_list(pid, kind, editable)
        _attachment_list(test.get("attachments", []), f"test_{pid}_{kind}")


# ---------------------------------------------------------------------------
# Handover: the client's delivery / acceptance confirmation (signed document) and the client's feedback
# after delivery. Both live on the Delivery stage (handover fields and "client_feedback").
# ---------------------------------------------------------------------------

_ACCEPTANCE = ["Pending", "Accepted", "Accepted with remarks", "Rejected"]
_ACCEPTANCE_BADGES = {"Pending": "gray", "Accepted": "green", "Accepted with remarks": "orange", "Rejected": "red"}
_FEEDBACK_CRITERIA = ["Quality of work", "Timely delivery", "Communication & coordination",
                      "Technical competence of the team", "Documentation & training", "Overall satisfaction"]
_RECOMMEND = ["Yes", "Maybe", "No"]


def _stars(score) -> str:
    return "★" * int(score) + "☆" * (5 - int(score)) if score else "—"


def _average_rating(feedback: dict) -> float | None:
    scores = [v for v in (feedback.get("ratings") or {}).values() if v]
    return round(sum(scores) / len(scores), 1) if scores else None


def client_document_data(project: dict) -> dict:
    """What the printable certificate and feedback form are pre-filled with."""
    pid = project["id"]
    life = _lifecycle(pid)
    po, handover = life.get("po", {}), life.get("delivery", {})
    fmt = lambda d: d.strftime("%d %b %Y") if d else ""
    tests = []
    for kind, (short, name, *_rest) in _TESTS.items():
        t = handover.get(kind) or {}
        if t:
            tests.append([f"{short} · {name}", fmt(t.get("actual") or t.get("planned")), t.get("result", ""),
                          t.get("witness", "")])
    warranty = handover.get("warranty_months")
    return {"project": project["project"], "customer": project["customer"], "po_number": po.get("po_number", ""),
            "po_date": fmt(po.get("date")) if _po_received(pid) else "", "handover_date": fmt(handover.get("date")),
            "dc_number": handover.get("dc_number", ""), "scope": handover.get("scope", ""),
            "warranty": (f"{warranty:g} months" + (f" (until {fmt(handover.get('warranty_until'))})"
                                                   if handover.get("warranty_until") else "")) if warranty else "",
            "tests": tests, "criteria": _FEEDBACK_CRITERIA, "generated": date.today().strftime("%d %b %Y")}


def _client_pdf(project_id: int, which: str) -> bytes:
    import report
    data = client_document_data(_project_row(project_id))
    return report.build_certificate(data) if which == "certificate" else report.build_feedback_form(data)


@st.dialog("Delivery confirmation & handover", width="large")
def _handover_dialog(pid: int) -> None:
    record = _stage(pid, "delivery")
    with st.form(f"handover_{pid}", border=False):
        cols = st.columns(3)
        handed = cols[0].date_input("Handover date", value=record.get("date"), format="DD/MM/YYYY")
        dc = cols[1].text_input("Delivery challan / DC no.", value=record.get("dc_number", ""))
        acceptance = cols[2].selectbox("Client acceptance", _ACCEPTANCE,
                                       index=_index_of(_ACCEPTANCE, record.get("acceptance"), 0))
        cols = st.columns(3)
        by = cols[0].text_input("Handed over by (our team)", value=record.get("person", ""))
        received = cols[1].text_input("Received by (client)", value=record.get("received_by", ""))
        designation = cols[2].text_input("Designation", value=record.get("receiver_designation", ""))
        scope = st.text_area("Scope delivered", value=record.get("scope", ""), height=80,
                             placeholder="e.g. 1 x MCC panel, PLC & SCADA system, installation, commissioning, "
                                         "as-built drawings and O&M manuals")
        cols = st.columns(3)
        warranty = cols[0].number_input("Warranty (months)", min_value=0.0, step=1.0,
                                        value=float(record.get("warranty_months") or 12))
        confirmed = cols[1].toggle("Signed confirmation received", value=bool(record.get("confirmation_signed")))
        remarks = st.text_area("Client remarks / open points", value=record.get("handover_remarks", ""), height=80)
        uploads = st.file_uploader("Attach the signed confirmation (delivery challan, acceptance / completion "
                                   "certificate)", accept_multiple_files=True)
        saved = st.form_submit_button("Save", type="primary", icon=":material/save:")
    if not saved:
        return
    until = None
    if handed and warranty:
        months = int(warranty)
        year, month = handed.year + (handed.month - 1 + months) // 12, (handed.month - 1 + months) % 12 + 1
        until = date(year, month, min(handed.day, 28))
    record.update(date=handed, dc_number=dc.strip(), acceptance=acceptance, person=by.strip(),
                  received_by=received.strip(), receiver_designation=designation.strip(), scope=scope.strip(),
                  warranty_months=warranty, warranty_until=until, confirmation_signed=confirmed,
                  handover_remarks=remarks.strip())
    record.setdefault("confirmation_files", []).extend(_files_from_upload(uploads))
    if acceptance in ("Accepted", "Accepted with remarks") and handed and record.get("status") not in _CLOSED:
        record["status"] = "Done"  # handed over and accepted: the project is complete
    _sync_project_progress(pid)
    project = _project_row(pid) or {}
    _notify(f"{project.get('project', '')} · handover · {acceptance.lower()}")


@st.dialog("Client feedback after delivery", width="large")
def _client_feedback_dialog(pid: int) -> None:
    feedback = _stage(pid, "delivery").get("client_feedback") or {}
    ratings = feedback.get("ratings") or {}
    with st.form(f"client_feedback_{pid}", border=False):
        cols = st.columns(3)
        when = cols[0].date_input("Date", value=feedback.get("date") or date.today(), format="DD/MM/YYYY")
        given_by = cols[1].text_input("Given by (client)", value=feedback.get("given_by", ""))
        designation = cols[2].text_input("Designation", value=feedback.get("designation", ""))
        st.markdown("**Ratings** · 1 star = very poor, 5 stars = excellent")
        new_ratings = {}
        cols = st.columns(2)
        for i, criterion in enumerate(_FEEDBACK_CRITERIA):
            with cols[i % 2]:
                st.caption(criterion)
                stars = st.feedback("stars", key=f"cf_{pid}_{i}",
                                    default=(ratings.get(criterion) - 1) if ratings.get(criterion) else None)
                new_ratings[criterion] = stars + 1 if stars is not None else None
        recommend = st.segmented_control("Would they recommend us?", _RECOMMEND, default=feedback.get("recommend"))
        good = st.text_area("What we did well", value=feedback.get("good", ""), height=70)
        improve = st.text_area("What we can improve / complaints", value=feedback.get("improve", ""), height=70)
        uploads = st.file_uploader("Attach the filled / signed feedback form", accept_multiple_files=True)
        saved = st.form_submit_button("Save feedback", type="primary", icon=":material/save:")
    if not saved:
        return
    record = _stage(pid, "delivery")
    files = (record.get("client_feedback") or {}).get("attachments", [])
    record["client_feedback"] = {"date": when, "given_by": given_by.strip(), "designation": designation.strip(),
                                 "ratings": new_ratings, "recommend": recommend, "good": good.strip(),
                                 "improve": improve.strip(), "recorded_by": _me() or "",
                                 "attachments": files + _files_from_upload(uploads)}
    project = _project_row(pid) or {}
    avg = _average_rating(record["client_feedback"])
    _notify(f"{project.get('project', '')} · client feedback" + (f" · {avg:g}/5" if avg else ""))


def _handover_section(project: dict) -> None:
    pid = project["id"]
    record = _lifecycle(pid).get("delivery", {})
    editable = _can_edit_stage(pid, "delivery")
    fmt = lambda d: d.strftime("%d %b %Y") if d else "—"
    st.subheader("Handover & client feedback")
    st.caption("After delivery: get the client's signed delivery / acceptance confirmation, then their feedback. "
               "Download the forms, send them to the client, and attach the signed copies here.")
    left, right = st.columns(2)
    with left, st.container(border=True):
        acceptance = record.get("acceptance") or "Pending"
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**Delivery confirmation** · handover  \n:{_ACCEPTANCE_BADGES.get(acceptance, 'gray')}-badge"
                        f"[{acceptance}]" + (" :green-badge[:material/verified: Signed copy received]"
                                             if record.get("confirmation_signed") else ""), width="stretch")
            if editable and st.button("Edit", icon=":material/edit:", key=f"handover_edit_{pid}"):
                _handover_dialog(pid)
        if record.get("date") or record.get("received_by"):
            receiver = " · ".join(x for x in (record.get("received_by"), record.get("receiver_designation")) if x)
            facts = [("Handover date", fmt(record.get("date"))), ("DC no.", record.get("dc_number") or "—"),
                     ("Handed over by", record.get("person") or "—"), ("Received by", receiver or "—"),
                     ("Warranty", (f"{record['warranty_months']:g} months · until {fmt(record.get('warranty_until'))}"
                                   if record.get("warranty_months") else "—"))]
            cols = st.columns(3)
            for i, (label, value) in enumerate(facts):
                cols[i % 3].caption(label)
                cols[i % 3].write(value)
            if record.get("scope"):
                st.caption("Scope delivered")
                st.write(record["scope"])
            if record.get("handover_remarks"):
                st.caption("Client remarks / open points")
                st.write(record["handover_remarks"])
        else:
            st.caption("Not handed over yet. Record the handover date, who received it, the acceptance and the "
                       "signed confirmation.")
        st.download_button("Download acceptance certificate (PDF)", data=lambda: _client_pdf(pid, "certificate"),
                           file_name=f"{project['project']} - delivery acceptance certificate.pdf".replace("/", "-"),
                           mime="application/pdf", icon=":material/description:", on_click="ignore",
                           key=f"cert_pdf_{pid}", help="Pre-filled with the project, PO, handover and test details, "
                                                       "for the client to sign")
        _attachment_list(record.get("confirmation_files", []), f"handover_{pid}")
    with right, st.container(border=True):
        feedback = record.get("client_feedback") or {}
        avg = _average_rating(feedback)
        with st.container(horizontal=True, vertical_alignment="center"):
            badge = (f":{'green' if avg >= 4 else 'orange' if avg >= 3 else 'red'}-badge[{avg:g} / 5]" if avg
                     else ":gray-badge[No feedback yet]")
            st.markdown(f"**Client feedback** · after delivery  \n{badge}"
                        + (f" :blue-badge[Recommends us: {feedback['recommend']}]" if feedback.get("recommend") else ""),
                        width="stretch")
            if editable and st.button("Record feedback" if not feedback else "Edit", icon=":material/rate_review:",
                                      key=f"client_feedback_edit_{pid}"):
                _client_feedback_dialog(pid)
        if feedback:
            st.caption(f"{fmt(feedback.get('date'))} · "
                       + " · ".join(x for x in (feedback.get("given_by"), feedback.get("designation")) if x))
            for criterion in _FEEDBACK_CRITERIA:
                score = (feedback.get("ratings") or {}).get(criterion)
                st.markdown(f"{criterion}: :orange[{_stars(score)}]" if score else f"{criterion}: :gray[—]")
            if feedback.get("good"):
                st.caption("What we did well")
                st.write(feedback["good"])
            if feedback.get("improve"):
                st.caption("What we can improve")
                st.write(feedback["improve"])
        else:
            st.caption("Once delivered, send the feedback form to the client and record their ratings here.")
        st.download_button("Download feedback form (PDF)", data=lambda: _client_pdf(pid, "feedback"),
                           file_name=f"{project['project']} - client feedback form.pdf".replace("/", "-"),
                           mime="application/pdf", icon=":material/description:", on_click="ignore",
                           key=f"feedback_pdf_{pid}", help="A form for the client to fill in and sign")
        _attachment_list(feedback.get("attachments", []), f"client_feedback_{pid}")


def _delivery_testing() -> None:
    st.title("Delivery & testing")
    st.write("Delivery, installation, testing, commissioning and handover of each project.")
    project = _select_project("delivery_project")
    if project is None:
        return
    pid = project["id"]
    rows = _deliveries(pid)
    stage = _lifecycle(pid).get("delivery", {})

    cols = st.columns(6)
    delivery = _delivery_date(project.get("target_delivery"))
    late = delivery and delivery < date.today() and _stage_status(pid, "delivery") not in _CLOSED
    confirmed = _delivery_confirmed(project)
    late = late and confirmed
    cols[5].metric("Delivery date", "Not confirmed" if not confirmed else delivery.strftime("%d %b %Y")
                   if delivery else "Not set",
                   delta=f"{(date.today() - delivery).days} days late" if late else None, delta_color="inverse",
                   help="Date the project must be delivered to the customer. Set it in the Delivery date column "
                        "on the Leads page.")
    cols[0].metric("Delivery stage", _stage_status(pid, "delivery"))
    short = {"Passed with punch points": "Passed + punch", "Failed - re-test needed": "Failed", "Waived by client": "Waived"}
    cols[1].metric("FAT", short.get(_test_result(pid, "fat"), _test_result(pid, "fat")),
                   help=f"Factory acceptance test: {_test_result(pid, 'fat')}")
    cols[2].metric("SAT", short.get(_test_result(pid, "sat"), _test_result(pid, "sat")),
                   help=f"Site acceptance test: {_test_result(pid, 'sat')}")
    cols[3].metric("Open punch points", str(_open_punch(pid)),
                   help="Open points from FAT and SAT, plus log entries with issues found or rejected")
    cols[4].metric("Client acceptance", stage.get("acceptance") or "Pending")
    st.caption("Delivery stage and client acceptance are set in the **Project Tracker** "
               "(Phase 2 · Delivery, testing & handover).")

    st.subheader("Acceptance tests")
    st.caption("FAT at our workshop before dispatch → delivery & installation → commissioning → SAT at site → "
               "handover. Record the plan, witnesses, result and client sign-off, and track punch points to closure.")
    left, right = st.columns(2)
    with left:
        _test_card(pid, "fat")
    with right:
        _test_card(pid, "sat")

    _handover_section(project)

    st.subheader(f"Delivery & testing log ({len(rows)})")
    if not rows:
        st.info("Nothing recorded yet for this project.")
    for row in sorted(rows, key=lambda r: r.get("date") or date.min):
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                with st.container(width="stretch"):
                    when = row["date"].strftime("%d %b %Y") if row.get("date") else "No date"
                    color = _DELIVERY_BADGES.get(row["result"], "gray")
                    lines = [f"**{row['activity']}** · {when} · :{color}-badge[{row['result']}]"]
                    if row.get("description"):
                        lines.append(row["description"])
                    people = [p for p in (f"By: {row['done_by']}" if row.get("done_by") else "",
                                          f"Client: {row['client']}" if row.get("client") else "") if p]
                    if people:
                        lines.append(":gray[" + " · ".join(people) + "]")
                    if row.get("notes"):
                        lines.append(f":gray[{row['notes']}]")
                    st.markdown("  \n".join(lines))
                if not _can_change(row, row.get("project_id")):
                    st.markdown(":gray[:material/lock:]", help=_owner_note(row), width="content")
                else:
                    if st.button("Edit", icon=":material/edit:", key=f"delivery_edit_{row['id']}"):
                        _edit_delivery(row["id"])
                    with st.popover("Delete", icon=":material/delete:", key=f"delivery_delete_{row['id']}"):
                        st.write(f"Delete **{row['activity']}** ({when}) and its files? This can't be undone.")
                        st.button("Yes, delete", type="primary", icon=":material/delete:",
                                  key=f"delivery_confirm_{row['id']}", on_click=_delete_delivery,
                                  args=(row["id"],))
            _attachment_list(row.get("attachments", []), f"delivery_{row['id']}")

    form = f"delivery_{pid}"
    adding = st.session_state.setdefault("projectflow_adding_delivery", set())
    if pid not in adding:
        st.button("Add delivery / testing entry", icon=":material/add:", type="primary", key=f"{form}_open",
                  on_click=adding.add, args=(pid,))
        return
    version = _form_version(form)
    with st.form(f"{form}_{version}"):
        st.markdown("**New delivery / testing entry**")
        values = _delivery_fields({}, f"{form}_{version}")
        uploads = st.file_uploader("Attach files from PC (test reports, delivery challan, photos)",
                                   accept_multiple_files=True, key=f"{form}_files_{version}")
        with st.container(horizontal=True):
            submitted = st.form_submit_button("Save entry", type="primary", icon=":material/save:")
            closed = st.form_submit_button("Close", icon=":material/close:")
    if closed:
        adding.discard(pid)
        _reset_form(form)
        st.rerun()
    if submitted:
        if not values["activity"]:
            st.error("Select or type the activity.")
            return
        _data()["deliveries"].append({"id": uuid.uuid4().hex, "project_id": pid, **values,
                                      "attachments": _files_from_upload(uploads)})
        adding.discard(pid)
        _reset_form(form)
        _notify(f"{project['project']} · {values['activity']} · {values['result'].lower()}")


# ---------------------------------------------------------------------------
# Entry lists with an Edit button on each row
# ---------------------------------------------------------------------------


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
    elif view in ("Leads", "Projects"):
        _projects()
    elif view in ("Project Tracker", "Inquiry tracker"):
        _tracker()
    elif view == "BOQ":
        _boq()
    elif view == "Design & reviews":
        _design()
    elif view in ("Procurement", "Project costs"):
        _costs()
    elif view in ("Delivery & testing", "Inspection & delivery"):
        _delivery_testing()
    elif view == "Assign tasks":
        import tasks
        tasks.assign_tasks_page()
    elif view == "My tasks":
        import tasks
        tasks.my_tasks_page()
