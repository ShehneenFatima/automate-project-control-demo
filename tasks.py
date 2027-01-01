"""Task assignment.

The manager (Sir Murad) assigns any task to an employee on the "Assign tasks" page. Each
employee sees the tasks assigned to them on "My tasks" and marks them started or complete.
Both pages read the same saved task, so the manager sees progress as soon as it is updated.

Who can assign tasks, and to whom, comes from the Users page (users.py).
"""

from __future__ import annotations

import uuid
from datetime import date

import pandas as pd
import streamlit as st

import project_control as pc
import users

PRIORITIES = ["Low", "Normal", "High", "Urgent"]
NOT_STARTED, IN_PROGRESS, COMPLETED = "Not started", "In progress", "Completed"
STATUSES = [NOT_STARTED, IN_PROGRESS, COMPLETED]
_PRIORITY_COLOR = {"Urgent": "red", "High": "orange", "Normal": "blue", "Low": "gray"}
_PRIORITY_ORDER = {p: i for i, p in enumerate(reversed(PRIORITIES))}  # Urgent first


# ---------------------------------------------------------------------------
# People and roles (kept on the Users page; see users.py)
# ---------------------------------------------------------------------------

def logins() -> list[str]:
    return users.people()


def display_name(user: str) -> str:
    return users.display_name(user)


def is_manager(user: str | None) -> bool:
    """Admins, or anyone given the Assign tasks page on the Users page."""
    return bool(user) and users.can_open(user, "Assign tasks")


def _current_user() -> str:
    return st.session_state.get("user", "")


# ---------------------------------------------------------------------------
# Task records (saved like every other entry: one database row per task)
# ---------------------------------------------------------------------------

def _tasks() -> list[dict]:
    return pc._data().setdefault("tasks", [])


def _task(task_id: str) -> dict | None:
    return next((t for t in _tasks() if t.get("id") == task_id), None)


def _is_overdue(task: dict) -> bool:
    return task.get("status") != COMPLETED and bool(task.get("due")) and task["due"] < date.today()


def _sort_key(task: dict):
    return (task.get("status") == COMPLETED, task.get("due") or date.max,
            _PRIORITY_ORDER.get(task.get("priority"), 9), task.get("assigned_on") or date.min)


def open_count(user: str) -> int:
    return sum(1 for t in _tasks() if t.get("assignee") == user and t.get("status") != COMPLETED)


def _lead_label(project_id) -> str:
    project = next((p for p in pc._saved_projects() if p.get("id") == project_id), None)
    return pc._project_label(project) if project else ""


def _set_status(task_id: str, status: str, note: str | None = None) -> None:
    task = _task(task_id)
    if task is None:
        return
    task["status"] = status
    if status == IN_PROGRESS and not task.get("started_on"):
        task["started_on"] = date.today()
    if status == COMPLETED:
        task["completed_on"] = date.today()
        if note is not None:
            task["completion_note"] = note.strip()
    else:
        task["completed_on"] = None
    task["updated_by"] = _current_user()
    pc._log(f"Task '{task['title']}' marked {status.lower()} by {display_name(_current_user())}")
    pc._save_changes()


def _complete(task_id: str) -> None:
    _set_status(task_id, COMPLETED, st.session_state.get(f"task_note_{task_id}", ""))


# ---------------------------------------------------------------------------
# Small display helpers
# ---------------------------------------------------------------------------

def _fmt(day) -> str:
    return day.strftime("%d %b %Y") if day else "—"


def _due_badge(task: dict) -> str:
    due = task.get("due")
    if not due:
        return ":gray-badge[No due date]"
    if task.get("status") == COMPLETED:
        return f":gray-badge[Due {_fmt(due)}]"
    days = (due - date.today()).days
    if days < 0:
        return f":red-badge[:material/schedule: Overdue by {-days} day{'s' if days != -1 else ''} · {_fmt(due)}]"
    if days == 0:
        return ":orange-badge[:material/schedule: Due today]"
    if days <= 2:
        return f":orange-badge[:material/schedule: Due {_fmt(due)}]"
    return f":gray-badge[:material/event: Due {_fmt(due)}]"


def _priority_badge(task: dict) -> str:
    priority = task.get("priority", "Normal")
    return f":{_PRIORITY_COLOR.get(priority, 'gray')}-badge[{priority} priority]"


def _status_badge(task: dict) -> str:
    status = task.get("status", NOT_STARTED)
    if status == COMPLETED:
        return f":green-badge[:material/check_circle: Completed {_fmt(task.get('completed_on'))}]"
    if status == IN_PROGRESS:
        return ":blue-badge[:material/pending: In progress]"
    return ":gray-badge[:material/radio_button_unchecked: Not started]"


def _frame(tasks: list[dict], with_assignee: bool) -> pd.DataFrame:
    rows = []
    for t in tasks:
        row = {"Task": t["title"]}
        if with_assignee:
            row["Assigned to"] = display_name(t.get("assignee", ""))
        row.update({
            "Priority": t.get("priority", "Normal"),
            "Status": ("Overdue" if _is_overdue(t) else t.get("status", NOT_STARTED)),
            "Assigned on": t.get("assigned_on"),
            "Due": t.get("due"),
            "Completed on": t.get("completed_on"),
            "Lead": _lead_label(t.get("project_id")),
            "Employee note": t.get("completion_note", ""),
        })
        rows.append(row)
    return pd.DataFrame(rows)


_DATE_COLUMNS = {name: st.column_config.DateColumn(name, format="DD MMM YYYY")
                 for name in ("Assigned on", "Due", "Completed on")}


# ---------------------------------------------------------------------------
# Manager: Assign tasks
# ---------------------------------------------------------------------------

def _task_form(task: dict | None) -> None:
    """Fields for a new task (task=None) or for editing one."""
    people = logins()
    current = (task or {}).get("assignee")
    if current and current not in people:
        people.append(current)
    projects = pc._saved_projects()
    lead_ids = [None, *[p["id"] for p in projects]]
    lead_index = lead_ids.index(task.get("project_id")) if task and task.get("project_id") in lead_ids else 0

    with st.form(f"task_form_{(task or {}).get('id', 'new')}", border=False):
        title = st.text_input("Task", value=(task or {}).get("title", ""),
                              placeholder="e.g. Prepare BOQ for FFC control panel")
        details = st.text_area("Details (optional)", value=(task or {}).get("details", ""), height=100)
        left, right = st.columns(2)
        with left:
            assignee = st.selectbox("Assign to", people, index=people.index(current) if current in people else None,
                                    format_func=display_name, placeholder="Choose an employee")
            due = st.date_input("Due date", value=(task or {}).get("due"), format="DD/MM/YYYY")
        with right:
            priority = st.selectbox("Priority", PRIORITIES,
                                    index=PRIORITIES.index((task or {}).get("priority", "Normal")))
            lead = st.selectbox("Related lead (optional)", lead_ids, index=lead_index,
                                format_func=lambda pid: _lead_label(pid) if pid else "None")
        status = None
        if task:
            status = st.segmented_control("Status", STATUSES, default=task.get("status", NOT_STARTED),
                                          required=True)
        submitted = st.form_submit_button("Save changes" if task else "Assign task", type="primary",
                                          icon=":material/send:" if not task else ":material/save:")
    if not submitted:
        return
    if not title.strip():
        st.error("Write what the task is.")
        return
    if not assignee:
        st.error("Choose who the task is for.")
        return
    if task is None:
        task = {"id": uuid.uuid4().hex, "assigned_on": date.today(), "assigned_by": _current_user(),
                "status": NOT_STARTED, "started_on": None, "completed_on": None, "completion_note": ""}
        _tasks().append(task)
        message = f"Task assigned to {display_name(assignee)}: {title.strip()}"
    else:
        message = f"Task updated: {title.strip()}"
    task.update({"title": title.strip(), "details": details.strip(), "assignee": assignee,
                 "due": due, "priority": priority, "project_id": lead})
    if status and status != task.get("status"):
        task["status"] = status
        task["completed_on"] = date.today() if status == COMPLETED else None
        if status == IN_PROGRESS and not task.get("started_on"):
            task["started_on"] = date.today()
    pc._notify(message)


@st.dialog("Assign a task", width="medium")
def _new_task_dialog() -> None:
    _task_form(None)


@st.dialog("Edit task", width="medium")
def _edit_task_dialog(task_id: str) -> None:
    task = _task(task_id)
    if task is None:
        st.info("This task was deleted.")
        return
    _task_form(task)


def _delete_task(task_id: str) -> None:
    task = _task(task_id)
    if task is None:
        return
    _tasks().remove(task)
    pc._log(f"Task deleted: {task['title']}")
    pc._save_changes()
    st.session_state.projectflow_notice = f"Task deleted: {task['title']}"


def assign_tasks_page() -> None:
    if not is_manager(_current_user()):
        st.error("Only the manager can assign tasks.")
        return
    title_col, action_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        st.title("Assign tasks")
    with action_col:
        with st.container(horizontal_alignment="right"):
            if st.button("Assign a task", type="primary", icon=":material/add_task:"):
                _new_task_dialog()
    st.write("Give any task to an employee. They see it under **My tasks** and mark it started or complete; "
             "the status updates here. Only you can see this page.")
    if not logins():
        st.warning("No logins are set up, so there is nobody to assign tasks to.")

    tasks = sorted(_tasks(), key=_sort_key)
    month_start = date.today().replace(day=1)
    with st.container(horizontal=True):
        st.metric("Open", sum(t.get("status") != COMPLETED for t in tasks), border=True)
        st.metric("In progress", sum(t.get("status") == IN_PROGRESS for t in tasks), border=True)
        st.metric("Overdue", sum(_is_overdue(t) for t in tasks), border=True)
        st.metric("Completed this month",
                  sum(t.get("status") == COMPLETED and (t.get("completed_on") or date.min) >= month_start
                      for t in tasks), border=True)

    if not tasks:
        st.info("No tasks yet. Click **Assign a task** to give the first one.")
        return

    filter_col, show_col = st.columns([2, 3], vertical_alignment="bottom")
    with filter_col:
        people = sorted({t.get("assignee", "") for t in tasks}, key=display_name)
        who = st.multiselect("Employee", people, format_func=display_name, placeholder="All employees")
    with show_col:
        show = st.segmented_control("Show", ["Open", "Overdue", "Completed", "All"], default="Open",
                                    required=True, key="assign_tasks_show")
    shown = [t for t in tasks if not who or t.get("assignee") in who]
    shown = {
        "Open": [t for t in shown if t.get("status") != COMPLETED],
        "Overdue": [t for t in shown if _is_overdue(t)],
        "Completed": [t for t in shown if t.get("status") == COMPLETED],
    }.get(show, shown)

    if not shown:
        st.info("No tasks match these filters.")
    else:
        event = st.dataframe(
            _frame(shown, with_assignee=True), hide_index=True, width="stretch",
            on_select="rerun", selection_mode="single-row", key="assign_tasks_table",
            column_config={**_DATE_COLUMNS, "Task": st.column_config.TextColumn(width="large")},
        )
        picked = event.selection.rows
        if picked:
            task = shown[picked[0]]
            with st.container(border=True):
                st.markdown(f"**{task['title']}** · {display_name(task.get('assignee', ''))}")
                st.markdown(" ".join([_status_badge(task), _priority_badge(task), _due_badge(task)]))
                if task.get("details"):
                    st.write(task["details"])
                if task.get("completion_note"):
                    st.caption(f"Employee note: {task['completion_note']}")
                with st.container(horizontal=True):
                    if st.button("Edit", icon=":material/edit:", key=f"edit_task_{task['id']}"):
                        _edit_task_dialog(task["id"])
                    if task.get("status") == COMPLETED:
                        st.button("Reopen", icon=":material/undo:", key=f"reopen_task_{task['id']}",
                                  on_click=_set_status, args=(task["id"], NOT_STARTED))
                    with st.popover("Delete", icon=":material/delete:"):
                        st.write("Delete this task for everyone?")
                        st.button("Yes, delete", type="primary", key=f"delete_task_{task['id']}",
                                  on_click=_delete_task, args=(task["id"],))
        else:
            st.caption("Click a row to edit, reopen or delete a task.")

    st.subheader("By employee")
    summary = []
    for person in sorted({t.get("assignee", "") for t in tasks}, key=display_name):
        mine = [t for t in tasks if t.get("assignee") == person]
        summary.append({
            "Employee": display_name(person),
            "Open": sum(t.get("status") != COMPLETED for t in mine),
            "In progress": sum(t.get("status") == IN_PROGRESS for t in mine),
            "Overdue": sum(_is_overdue(t) for t in mine),
            "Completed": sum(t.get("status") == COMPLETED for t in mine),
        })
    st.dataframe(pd.DataFrame(summary), hide_index=True, width="content")


# ---------------------------------------------------------------------------
# Employee: My tasks
# ---------------------------------------------------------------------------

def _task_card(task: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{task['title']}**")
        st.markdown(" ".join([_status_badge(task), _priority_badge(task), _due_badge(task)]))
        if task.get("details"):
            st.write(task["details"])
        facts = [f"Assigned by {display_name(task.get('assigned_by', ''))} on {_fmt(task.get('assigned_on'))}"]
        if task.get("started_on"):
            facts.append(f"started {_fmt(task['started_on'])}")
        lead = _lead_label(task.get("project_id"))
        if lead:
            facts.append(f"lead: {lead}")
        st.caption(" · ".join(facts))
        with st.container(horizontal=True):
            if task.get("status") == NOT_STARTED:
                st.button("Start", icon=":material/play_arrow:", key=f"start_task_{task['id']}",
                          on_click=_set_status, args=(task["id"], IN_PROGRESS))
            with st.popover("Mark complete", icon=":material/check:", type="primary"):
                st.text_area("Note for Sir (optional)", key=f"task_note_{task['id']}",
                             placeholder="What was done, file location, anything pending…")
                st.button("Complete task", type="primary", key=f"complete_task_{task['id']}",
                          on_click=_complete, args=(task["id"],))


def _my_stages(user: str) -> list[dict]:
    """Project stages the team lead assigned to this user (open ones first)."""
    rows = []
    for project in pc._data()["projects"]:
        if not project.get("saved"):
            continue
        stages = pc._data()["lifecycle"].get(project["id"], {})
        for key, title, *_ in pc._LIFECYCLE:
            record = stages.get(key, {})
            if user in (record.get("assignees") or []):
                rows.append({"Project": pc._project_label(project), "Stage": title,
                             "Status": record.get("status", "Not started"),
                             "Assigned by": display_name(record.get("assigned_by", "")),
                             "Assigned on": record.get("assigned_on"),
                             "Due": record.get("plan_end"), "Team lead": project.get("assigned_to") or ""})
    return sorted(rows, key=lambda r: (r["Status"] in pc._CLOSED, r["Due"] or date.max))


def _stages_section(user: str) -> None:
    stages = _my_stages(user)
    if not stages:
        return
    open_stages = [r for r in stages if r["Status"] not in pc._CLOSED]
    st.subheader(f"Project stages assigned to you ({len(open_stages)} open)")
    st.caption("Given to you by the team lead in **Project Tracker → Team & assignments**. Update them in the "
               "**Project Tracker**; a stage is closed when its status is Done or Not applicable.")
    st.dataframe(pd.DataFrame(stages), hide_index=True, width="stretch",
                 column_config={"Assigned on": st.column_config.DateColumn(format="DD MMM YYYY"),
                                "Due": st.column_config.DateColumn("Planned finish", format="DD MMM YYYY")})


def my_tasks_page() -> None:
    user = _current_user()
    st.title("My tasks")
    st.write("Tasks assigned to you. Click **Start** when you begin and **Mark complete** when done; "
             "your manager sees the update straight away.")
    mine = sorted((t for t in _tasks() if t.get("assignee") == user), key=_sort_key)
    open_tasks = [t for t in mine if t.get("status") != COMPLETED]
    done = sorted((t for t in mine if t.get("status") == COMPLETED),
                  key=lambda t: t.get("completed_on") or date.min, reverse=True)
    with st.container(horizontal=True):
        st.metric("To do", len(open_tasks), border=True)
        st.metric("Overdue", sum(_is_overdue(t) for t in open_tasks), border=True)
        st.metric("Completed", len(done), border=True)

    _stages_section(user)
    if mine:
        st.subheader("Tasks from your manager")
    if not open_tasks:
        st.success("You're all caught up: no open tasks.", icon=":material/task_alt:")
    for task in open_tasks:
        _task_card(task)

    if done:
        with st.expander(f"Completed tasks ({len(done)})", icon=":material/task_alt:"):
            event = st.dataframe(
                _frame(done, with_assignee=False).drop(columns=["Status", "Due"]), hide_index=True,
                width="stretch", on_select="rerun", selection_mode="single-row", key="my_done_table",
                column_config=_DATE_COLUMNS,
            )
            if event.selection.rows:
                task = done[event.selection.rows[0]]
                st.button(f"Reopen “{task['title']}”", icon=":material/undo:", key=f"my_reopen_{task['id']}",
                          on_click=_set_status, args=(task["id"], IN_PROGRESS))
            else:
                st.caption("Completed by mistake? Click the row to reopen it.")
