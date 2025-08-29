#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Daily Checklist — clean slate Streamlit app
- Local SQLite storage (no demo rows)
- Checkboxes to mark tasks done
- Fields: title, priority, due date, due time, category/tags, estimated mins, notes
- Filtering/sorting/search
- Export to CSV
Run:
  pip3 install -r requirements.txt
  streamlit run daily_checklist.py
"""
import sqlite3
from pathlib import Path
from datetime import datetime, date, time, timedelta
import pandas as pd
import streamlit as st

APP_TITLE = "Daily Checklist"
DB_PATH = Path("tasks.db")

PRIORITY_ORDER = ["Low", "Medium", "High", "Urgent"]
PRIORITY_TO_NUM = {p:i for i,p in enumerate(PRIORITY_ORDER)}
NUM_TO_PRIORITY = {i:p for p,i in PRIORITY_TO_NUM.items()}

# ---------- DB LAYER ----------
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 1,
            due_date TEXT,         -- 'YYYY-MM-DD' or NULL
            due_time TEXT,         -- 'HH:MM' or NULL
            tags TEXT,             -- comma-separated
            est_mins INTEGER,      -- estimated minutes
            notes TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT      -- timestamp when checked done; NULL if not done
        );
    """)
    conn.commit()
    return conn

def add_task(conn, **kwargs):
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("""
        INSERT INTO tasks (title, priority, due_date, due_time, tags, est_mins, notes, created_at, completed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL);
    """, (
        kwargs.get("title"),
        kwargs.get("priority", 1),
        kwargs.get("due_date"),
        kwargs.get("due_time"),
        kwargs.get("tags"),
        kwargs.get("est_mins"),
        kwargs.get("notes"),
        now
    ))
    conn.commit()

def update_task(conn, task_id, **kwargs):
    fields = []
    values = []
    for k, v in kwargs.items():
        fields.append(f"{k}=?")
        values.append(v)
    if not fields:
        return
    values.append(task_id)
    sql = f"UPDATE tasks SET {', '.join(fields)} WHERE id=?;"
    conn.execute(sql, tuple(values))
    conn.commit()

def delete_task(conn, task_id):
    conn.execute("DELETE FROM tasks WHERE id=?;", (task_id,))
    conn.commit()

def fetch_tasks_df(conn, include_completed=True):
    base = "SELECT id, title, priority, due_date, due_time, tags, est_mins, notes, created_at, completed_at FROM tasks"
    if include_completed:
        sql = base + " ORDER BY completed_at IS NOT NULL, priority DESC, due_date IS NULL, due_date, due_time IS NULL, due_time, created_at DESC;"
        q = pd.read_sql_query(sql, conn)
    else:
        sql = base + " WHERE completed_at IS NULL ORDER BY priority DESC, due_date IS NULL, due_date, due_time IS NULL, due_time, created_at DESC;"
        q = pd.read_sql_query(sql, conn)
    # Translate priority int -> label
    if not q.empty:
        q["priority_label"] = q["priority"].map(NUM_TO_PRIORITY).fillna("Medium")
    return q

def export_csv(conn, path="tasks_export.csv"):
    df = fetch_tasks_df(conn, include_completed=True)
    df.to_csv(path, index=False)
    return path

# ---------- HELPERS ----------
def parse_time_str(t: str | None):
    if not t:
        return None
    try:
        return datetime.strptime(t, "%H:%M").time()
    except Exception:
        return None

def is_overdue(row) -> bool:
    if pd.isna(row.get("completed_at")) is False and row["completed_at"]:
        return False
    d = row.get("due_date")
    t = row.get("due_time")
    if (pd.isna(d) or not d) and (pd.isna(t) or not t):
        return False
    # Build a datetime from due_date and/or due_time
    today = date.today()
    due_d = None
    if d and not pd.isna(d):
        try:
            due_d = datetime.strptime(d, "%Y-%m-%d").date()
        except Exception:
            due_d = None
    due_t = parse_time_str(t) if (t and not pd.isna(t)) else None

    if due_d and due_t:
        due_dt = datetime.combine(due_d, due_t)
    elif due_d and not due_t:
        # Treat as end-of-day
        due_dt = datetime.combine(due_d, time(23, 59))
    elif not due_d and due_t:
        # Treat as today at that time
        due_dt = datetime.combine(today, due_t)
    else:
        return False
    return datetime.now() > due_dt

def format_due(due_date, due_time):
    if due_date and due_time:
        return f"{due_date} {due_time}"
    elif due_date:
        return f"{due_date} 23:59"
    elif due_time:
        return f"Today {due_time}"
    else:
        return "—"

# ---------- UI ----------
st.set_page_config(page_title=APP_TITLE, page_icon="✅", layout="wide")
st.title(APP_TITLE)

conn = get_conn()

# ---- Sidebar: Add Task Form ----
with st.sidebar:
    st.header("➕ Add Task")
    with st.form("add_task_form", clear_on_submit=True):
        title = st.text_input("Title*", placeholder="What needs to get done?", max_chars=140)
        priority = st.select_slider("Priority", options=PRIORITY_ORDER, value="Medium")
        col1, col2 = st.columns(2)
        with col1:
            due_date = st.date_input("Due date", value=None)
        with col2:
            due_time = st.time_input("Due time", value=None, step=300, help="Optional")
        tags = st.text_input("Tags (comma-separated)", placeholder="finance, reporting, admin")
        est_mins = st.number_input("Est. minutes", min_value=0, max_value=24*60, value=0, step=5)
        notes = st.text_area("Notes", placeholder="Details, links, acceptance criteria…", height=80)
        submitted = st.form_submit_button("Add task", use_container_width=True)
        if submitted:
            if not title.strip():
                st.warning("Please enter a task title.")
            else:
                add_task(conn,
                         title=title.strip(),
                         priority=PRIORITY_TO_NUM[priority],
                         due_date=due_date.isoformat() if due_date else None,
                         due_time=due_time.strftime("%H:%M") if due_time else None,
                         tags=tags.strip() or None,
                         est_mins=int(est_mins) if est_mins else None,
                         notes=notes.strip() or None)
                st.success("Task added.")

    st.markdown("---")
    st.subheader("⚙️ Utilities")
    if st.button("Export all to CSV", use_container_width=True):
        path = export_csv(conn)
        st.download_button("Download tasks_export.csv", data=open(path, "rb").read(),
                           file_name="tasks_export.csv", mime="text/csv", use_container_width=True)
    if st.button("Delete ALL tasks (clean slate)", type="secondary", use_container_width=True):
        st.session_state["confirm_delete"] = True
    if st.session_state.get("confirm_delete"):
        st.error("This will permanently delete all tasks. Are you sure?")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Yes, delete everything"):
                conn.execute("DELETE FROM tasks;")
                conn.commit()
                st.session_state["confirm_delete"] = False
                st.success("All tasks deleted.")
        with c2:
            if st.button("Cancel"):
                st.session_state["confirm_delete"] = False

# ---- Filters row ----
f1, f2, f3, f4, f5 = st.columns([2,1,1,1,2])
with f1:
    search = st.text_input("Search", placeholder="Title, tags, notes…")
with f2:
    show_completed = st.toggle("Show completed", value=False)
with f3:
    only_today = st.toggle("Only today", value=True, help="Show tasks due today or with no due date.")
with f4:
    hide_overdue = st.toggle("Hide overdue", value=False)
with f5:
    sort_by = st.selectbox("Sort by", ["Priority", "Due date/time", "Created desc"])

# Fetch and filter
df = fetch_tasks_df(conn, include_completed=show_completed)

if not df.empty:
    # Derived fields
    df["overdue"] = df.apply(is_overdue, axis=1)
    df["due_display"] = df.apply(lambda r: format_due(r["due_date"], r["due_time"]), axis=1)
    df["done"] = df["completed_at"].notna()

    # Filter: today
    if only_today:
        today_str = date.today().isoformat()
        df = df[(df["due_date"].isna()) | (df["due_date"] == today_str)]

    # Filter: search
    if search:
        s = search.lower()
        def contains(row):
            blob = " ".join([
                str(row.get("title") or ""),
                NUM_TO_PRIORITY.get(int(row.get("priority", 1)), "Medium"),
                str(row.get("tags") or ""),
                str(row.get("notes") or ""),
            ]).lower()
            return s in blob
        df = df[df.apply(contains, axis=1)]

    # Filter: overdue hide
    if hide_overdue:
        df = df[~df["overdue"]]

    # Sorting
    if sort_by == "Priority":
        df = df.sort_values(["done", "priority"], ascending=[True, False])
    elif sort_by == "Due date/time":
        # Build a sortable due datetime
        def sort_key(r):
            # None handling: push missing to end
            dd = r.get("due_date")
            dt = r.get("due_time")
            d = None
            if pd.notna(dd) and dd:
                try:
                    d = datetime.strptime(dd, "%Y-%m-%d").date()
                except Exception:
                    d = None
            t = parse_time_str(dt) if (pd.notna(dt) and dt) else time(23, 59)
            if d:
                return datetime.combine(d, t)
            elif parse_time_str(dt):
                return datetime.combine(date.today(), parse_time_str(dt))
            return datetime.max
        df = df.sort_values(by="id", key=lambda s: s.index.map(lambda i: sort_key(df.loc[i])), ascending=True)
    else:
        df = df.sort_values(["done", "created_at"], ascending=[True, False])

# ---- Task list ----
st.subheader("Your Tasks")

if df is None or df.empty:
    st.info("No tasks yet. Use **Add Task** on the left to create your first task — clean slate!")
else:
    # Render cards with interactive checkboxes & action buttons
    for _, row in df.iterrows():
        tid = int(row["id"])
        with st.container(border=True):
            top = st.columns([0.1, 4, 1.2, 1.6, 0.9, 1.2])
            # Checkbox
            with top[0]:
                cb_key = f"done_{tid}"
                current = bool(row["done"])
                # Use a checkbox with immediate update
                checked = st.checkbox("", value=current, key=cb_key)
                if checked != current:
                    # Toggle status
                    ts = datetime.now().isoformat(timespec="seconds") if checked else None
                    update_task(conn, tid, completed_at=ts)
                    st.experimental_rerun()
            # Title
            with top[1]:
                ttl = row["title"]
                overdue_badge = " 🔴 OVERDUE" if row["overdue"] else ""
                if row["done"]:
                    st.markdown(f"~~{ttl}~~{overdue_badge}")
                else:
                    st.markdown(f"**{ttl}**{overdue_badge}")
                if row.get("notes"):
                    st.caption(row["notes"])
                if row.get("tags"):
                    st.caption(f"🏷️ {row['tags']}")
            # Priority
            with top[2]:
                st.write("Priority")
                st.write(NUM_TO_PRIORITY.get(int(row["priority"]), "Medium"))
            # Due
            with top[3]:
                st.write("Due")
                st.write(row["due_display"])
            # Est mins
            with top[4]:
                st.write("Est (m)")
                st.write(int(row["est_mins"]) if not pd.isna(row["est_mins"]) and row["est_mins"] is not None else "—")
            # Actions
            with top[5]:
                edit_exp = st.expander("✏️ Edit / 🗑️ Delete", expanded=False)
                with edit_exp:
                    with st.form(f"edit_{tid}"):
                        new_title = st.text_input("Title*", value=row["title"])
                        new_priority = st.select_slider("Priority", options=PRIORITY_ORDER, value=NUM_TO_PRIORITY[int(row["priority"])])
                        c1, c2 = st.columns(2)
                        with c1:
                            new_due_date = st.date_input("Due date", value=pd.to_datetime(row["due_date"]).date() if row["due_date"] else None)
                        with c2:
                            new_due_time = st.time_input("Due time", value=parse_time_str(row["due_time"]) if row["due_time"] else None, step=300)
                        new_tags = st.text_input("Tags", value=row["tags"] or "")
                        new_est = st.number_input("Est. minutes", min_value=0, max_value=24*60, value=int(row["est_mins"]) if row["est_mins"] else 0, step=5)
                        new_notes = st.text_area("Notes", value=row["notes"] or "", height=100)
                        c3, c4 = st.columns(2)
                        with c3:
                            save = st.form_submit_button("Save")
                        with c4:
                            del_btn = st.form_submit_button("Delete", type="secondary")
                    if save:
                        if not new_title.strip():
                            st.warning("Please enter a task title.")
                        else:
                            update_task(conn, tid,
                                        title=new_title.strip(),
                                        priority=PRIORITY_TO_NUM[new_priority],
                                        due_date=new_due_date.isoformat() if new_due_date else None,
                                        due_time=new_due_time.strftime("%H:%M") if new_due_time else None,
                                        tags=new_tags.strip() or None,
                                        est_mins=int(new_est) if new_est else None,
                                        notes=new_notes.strip() or None)
                            st.success("Saved.")
                            st.experimental_rerun()
                    if del_btn:
                        delete_task(conn, tid)
                        st.warning("Task deleted.")
                        st.experimental_rerun()

# Footer
st.markdown("---")
st.caption("Local-first • SQLite storage • Export anytime • No demo data inserted")
