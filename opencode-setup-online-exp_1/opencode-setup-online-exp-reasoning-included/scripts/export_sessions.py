"""Interactive OpenCode session exporter for fellow workflow.

Produces research-grade trajectory JSON with:
- Full tool inputs/outputs (no truncation)
- Error turn preservation
- Subagent child-session resolution (recursive)
- Schema introspection for unknown tables/columns
"""

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

TRAJECTORY_SCHEMA_VERSION = "1.0.0"

DB_PATH = os.path.expanduser("~/.local/share/opencode/opencode.db")

KNOWN_TABLES = {
    "session",
    "message",
    "part",
    "_litestream_lock",
    "_litestream_seq",
    "sqlite_sequence",
}

_PARENT_COL_CANDIDATES = (
    "parent_id",
    "parent_session_id",
    "parentID",
    "parentSessionID",
    "parent",
)

_RE_ATEM_BLOCK = re.compile(
    r"<atem:function_calls>.*?</atem:function_calls>", re.DOTALL
)
_RE_ATEM_UNCLOSED = re.compile(r"<atem:function_calls>.*", re.DOTALL)
_RE_ATEM_STRAY = re.compile(r"</?atem:\w+[^>]*>")
_RE_ROUTE_PREFIX = re.compile(r"to=\w+<\|message\|>")

MAX_CHILD_DEPTH = 5


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def get_db_connection():
    if not os.path.exists(DB_PATH):
        print(f"Error: OpenCode database not found at {DB_PATH}")
        sys.exit(1)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def discover_parent_column(conn):
    """Return the column name linking child sessions to their parent, or None."""
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(session);")
    cols = {row["name"] for row in cursor.fetchall()}
    for candidate in _PARENT_COL_CANDIDATES:
        if candidate in cols:
            return candidate
    return None


def inspect_schema(conn, parent_col):
    """Surface tables/columns the script doesn't handle yet."""
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row["name"] for row in cursor.fetchall()}
    unknown = tables - KNOWN_TABLES
    if unknown:
        print(f"  [!] Unknown tables: {unknown}")
        print("      These may contain data worth investigating.\n")

    cursor.execute("PRAGMA table_info(session);")
    session_cols = {row["name"] for row in cursor.fetchall()}
    expected = {
        "id",
        "title",
        "directory",
        "time_created",
        "time_updated",
        "summary_additions",
        "summary_deletions",
        "summary_files",
    }
    if parent_col:
        expected.add(parent_col)
    extra = session_cols - expected
    if extra:
        print(f"  [!] Session table has unhandled columns: {extra}\n")

    if parent_col:
        print(f"  [+] Found parent column '{parent_col}' — child sessions will be resolved.\n")
    else:
        print("  [!] No parent column found in session table.")
        print("      Subagent child sessions cannot be linked to parents.\n")

    cursor.execute("PRAGMA table_info(message);")
    msg_cols = {row["name"] for row in cursor.fetchall()}
    extra_msg = msg_cols - {"id", "session_id", "data", "time_created"}
    if extra_msg:
        print(f"  [!] Message table has extra columns: {extra_msg}\n")


# ---------------------------------------------------------------------------
# Session / message fetching
# ---------------------------------------------------------------------------


def fetch_root_sessions(conn, parent_col):
    """Fetch top-level sessions (no parent)."""
    parent_filter = (
        f"AND (s.{parent_col} IS NULL OR s.{parent_col} = '')"
        if parent_col
        else ""
    )
    query = f"""
        SELECT
            s.id AS session_id,
            s.title,
            s.directory,
            s.time_created,
            s.time_updated,
            s.summary_additions,
            s.summary_deletions,
            s.summary_files,
            json_extract(m.data, '$.modelID') AS model
        FROM session s
        JOIN message m ON s.id = m.session_id
        WHERE json_extract(m.data, '$.modelID') IS NOT NULL
          {parent_filter}
        GROUP BY s.id
        ORDER BY s.time_created DESC;
    """
    cursor = conn.cursor()
    cursor.execute(query)
    return cursor.fetchall()


def fetch_child_sessions(conn, parent_id, parent_col):
    """Fetch direct child sessions of a parent."""
    if not parent_col:
        return []
    cursor = conn.cursor()
    cursor.execute(
        f"""SELECT id, title, directory, time_created, time_updated,
                   summary_additions, summary_deletions, summary_files
            FROM session WHERE {parent_col} = ?
            ORDER BY time_created ASC""",
        (parent_id,),
    )
    return [dict(row) for row in cursor.fetchall()]


def count_all_children(conn, sessions, parent_col):
    """Count total child sessions across a list of root sessions."""
    if not parent_col:
        return 0
    total = 0
    for s in sessions:
        total += len(fetch_child_sessions(conn, s["session_id"], parent_col))
    return total


def fetch_messages(conn, session_id):
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, data, time_created FROM message WHERE session_id = ? ORDER BY time_created ASC;",
        (session_id,),
    )
    rows = cursor.fetchall()

    messages = []
    for row in rows:
        try:
            msg = json.loads(row["data"])
        except json.JSONDecodeError:
            continue

        cursor.execute(
            "SELECT data FROM part WHERE message_id = ? ORDER BY time_created ASC;",
            (row["id"],),
        )
        parts = []
        for p in cursor.fetchall():
            try:
                parts.append(json.loads(p["data"]))
            except json.JSONDecodeError:
                continue

        msg["parts"] = parts
        msg["_time_created"] = row["time_created"]
        messages.append(msg)

    return messages


# ---------------------------------------------------------------------------
# Text / content helpers
# ---------------------------------------------------------------------------


def _sanitize_filename(value):
    safe = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return safe[:40] if len(safe) > 40 else safe


def _ms_to_iso(ms):
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _clean_text(text):
    """Strip leaked model markup (XML function-call syntax) from text content."""
    if not text:
        return text
    cleaned = _RE_ATEM_BLOCK.sub("", text)
    cleaned = _RE_ATEM_UNCLOSED.sub("", cleaned)
    cleaned = _RE_ATEM_STRAY.sub("", cleaned)
    cleaned = _RE_ROUTE_PREFIX.sub("", cleaned)
    return cleaned.strip()


def _flatten_content(items):
    return "\n\n".join(str(s).strip() for s in items if s and str(s).strip())


# ---------------------------------------------------------------------------
# Part extraction helpers
# ---------------------------------------------------------------------------


def _extract_questions_from_tool(part):
    blocks = []
    try:
        inp = part.get("state", {}).get("input") or part.get("input", {})
        for q in inp.get("questions", []):
            qtext = q.get("question") or q.get("header", "")
            if not qtext:
                continue
            lines = [qtext]
            for opt in q.get("options", []):
                label = opt.get("label", "")
                desc = opt.get("description", "")
                if label:
                    lines.append(f"  - {label}" + (f" ({desc})" if desc else ""))
            blocks.append("\n".join(lines))
    except (TypeError, AttributeError):
        pass
    return blocks


def _extract_answers_from_tool(part):
    try:
        state = part.get("state", {})
        meta = state.get("metadata", {})
        answers = meta.get("answers", [])
        if answers:
            inp = state.get("input", {}) or {}
            qs = inp.get("questions", [])
            parts = []
            for i, q in enumerate(qs):
                qtext = q.get("question", "") or q.get("header", "")
                ans = answers[i] if i < len(answers) else []
                ans_str = ", ".join(ans) if isinstance(ans, list) else str(ans)
                if qtext and ans_str:
                    parts.append(f"{qtext}: {ans_str}")
            if parts:
                return "\n".join(parts)
        output = state.get("output", "")
        if output and "User has answered" in output:
            return output
    except (TypeError, AttributeError, IndexError):
        pass
    return ""


def _format_tool_call(part):
    """Extract complete tool call data — no truncation, all args, full output."""
    tool = part.get("tool", "")
    if not tool or tool == "question":
        return None

    state = part.get("state", {})
    inp = state.get("input") or part.get("input")

    result = {"tool": tool}

    if inp is not None:
        result["input"] = inp

    status = state.get("status")
    if status:
        result["status"] = status

    output = state.get("output")
    if output is not None:
        result["output"] = output

    error = state.get("error")
    if error is not None:
        result["error_message"] = error

    timing = state.get("time", {})
    if timing.get("start") and timing.get("end"):
        result["duration_ms"] = timing["end"] - timing["start"]

    metadata = state.get("metadata")
    if metadata:
        result["metadata"] = metadata

    return result


# ---------------------------------------------------------------------------
# Rollout builder
# ---------------------------------------------------------------------------


def build_rollout(messages):
    rollout = []
    turn = 1

    for msg in messages:
        role = msg.get("role", "")
        parts = msg.get("parts", [])
        msg_time = msg.get("time", {})

        if role == "user":
            texts = []
            for p in parts:
                if p.get("type") == "text" and p.get("text"):
                    texts.append(p["text"])
            content = _flatten_content(texts)
            if content:
                entry = {"turn": turn, "role": "user", "content": content}
                ts = _ms_to_iso(msg_time.get("created") or msg.get("_time_created"))
                if ts:
                    entry["timestamp"] = ts
                rollout.append(entry)
                turn += 1

        elif role == "assistant":
            reasoning_parts = []
            text_parts = []
            question_texts = []
            answer_content = None
            tool_calls = []

            for p in parts:
                ptype = p.get("type", "")
                if ptype == "reasoning" and p.get("text"):
                    reasoning_parts.append(p["text"])
                elif ptype == "text" and p.get("text"):
                    cleaned = _clean_text(p["text"])
                    if cleaned:
                        text_parts.append(cleaned)
                elif ptype == "tool" and p.get("tool") == "question":
                    qs = _extract_questions_from_tool(p)
                    question_texts.extend(qs)
                    ans = _extract_answers_from_tool(p)
                    if ans:
                        answer_content = ans
                elif ptype == "tool":
                    tc = _format_tool_call(p)
                    if tc:
                        tool_calls.append(tc)

            reasoning = _flatten_content(reasoning_parts)
            content_parts = question_texts + text_parts
            content = _flatten_content(content_parts)

            if reasoning or content or tool_calls or msg.get("error"):
                entry = {
                    "turn": turn,
                    "role": "assistant",
                    "content": content,
                }

                if reasoning:
                    entry["reasoning"] = reasoning

                if msg.get("error"):
                    entry["error"] = True
                    err = msg["error"]
                    if isinstance(err, str):
                        entry["error_message"] = err
                    elif isinstance(err, dict):
                        entry["error_message"] = err.get("message", json.dumps(err))

                ts = _ms_to_iso(msg_time.get("created") or msg.get("_time_created"))
                if ts:
                    entry["timestamp"] = ts

                completed_ts = _ms_to_iso(msg_time.get("completed"))
                if completed_ts:
                    entry["completed"] = completed_ts

                tokens = msg.get("tokens", {})
                reasoning_tokens = tokens.get("reasoning") or 0
                if reasoning_tokens == 0 and reasoning:
                    reasoning_tokens = len(reasoning) // 4
                    reasoning_tokens_estimated = True
                else:
                    reasoning_tokens_estimated = False
                token_total = (
                    (tokens.get("input") or 0)
                    + (tokens.get("output") or 0)
                    + reasoning_tokens
                )
                if token_total > 0:
                    entry["tokens"] = {
                        "input": tokens.get("input", 0),
                        "output": tokens.get("output", 0),
                        "reasoning": reasoning_tokens,
                    }
                    if reasoning_tokens_estimated:
                        entry["tokens"]["reasoning_estimated"] = True

                cost = msg.get("cost")
                if cost and cost > 0:
                    entry["cost"] = cost

                if tool_calls:
                    entry["tool_calls"] = tool_calls

                rollout.append(entry)
                turn += 1

            if answer_content:
                rollout.append(
                    {"turn": turn, "role": "user", "content": answer_content}
                )
                turn += 1

    return rollout


# ---------------------------------------------------------------------------
# Child-session resolution
# ---------------------------------------------------------------------------

_SESSION_ID_KEYS = (
    "sessionID",
    "session_id",
    "sessionId",
    "childSessionID",
    "child_session_id",
    "childSessionId",
    "id",
)


def _extract_session_ref(tool_call):
    """Try to pull a child session ID from a task tool call's metadata or input."""
    for container in (tool_call.get("metadata"), tool_call.get("input")):
        if not isinstance(container, dict):
            continue
        for key in _SESSION_ID_KEYS:
            val = container.get(key)
            if isinstance(val, str) and val.startswith("ses_"):
                return val
    return None


def build_child_export(conn, child_row, parent_col, depth):
    """Build the export dict for a single child session, recursively."""
    child_id = child_row["id"]
    messages = fetch_messages(conn, child_id)
    rollout = build_rollout(messages)

    export = {
        "session_id": child_id,
        "title": child_row.get("title", ""),
        "cwd": child_row.get("directory", ""),
        "summary": {
            "turns": len(rollout),
            "tool_calls": sum(len(t.get("tool_calls", [])) for t in rollout),
            "lines_added": child_row.get("summary_additions") or 0,
            "lines_deleted": child_row.get("summary_deletions") or 0,
            "files_changed": child_row.get("summary_files") or 0,
        },
        "rollout": rollout,
    }

    if depth < MAX_CHILD_DEPTH:
        grandchildren = fetch_child_sessions(conn, child_id, parent_col)
        if grandchildren:
            export["child_sessions"] = [
                build_child_export(conn, gc, parent_col, depth + 1)
                for gc in grandchildren
            ]

    return export


def resolve_children(conn, session_id, rollout, parent_col):
    """Find child sessions, build their exports, and cross-reference task tool calls."""
    children = fetch_child_sessions(conn, session_id, parent_col)
    if not children:
        return []

    child_exports = [
        build_child_export(conn, c, parent_col, depth=1) for c in children
    ]
    child_id_set = {ce["session_id"] for ce in child_exports}

    for entry in rollout:
        for tc in entry.get("tool_calls", []):
            if tc.get("tool") != "task":
                continue
            ref = _extract_session_ref(tc)
            if ref and ref in child_id_set:
                tc["child_session_id"] = ref

    return child_exports


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    print("\nScanning OpenCode database for sessions...\n")
    conn = get_db_connection()

    parent_col = discover_parent_column(conn)
    inspect_schema(conn, parent_col)

    sessions = fetch_root_sessions(conn, parent_col)

    if not sessions:
        print("No sessions found with an associated model.")
        sys.exit(0)

    child_total = count_all_children(conn, sessions, parent_col)
    print(f"Found {len(sessions)} root session(s)", end="")
    if child_total:
        print(f"  (+{child_total} subagent child session(s))")
    else:
        print()
    print()

    print(f"{'#':<4} | {'Date':<12} | {'Model':<20} | {'Task Title'}")
    print("-" * 80)

    for i, s in enumerate(sessions):
        dt = datetime.fromtimestamp(s["time_created"] / 1000).strftime("%Y-%m-%d")
        title = s["title"] if len(s["title"]) < 40 else s["title"][:37] + "..."
        n_children = len(fetch_child_sessions(conn, s["session_id"], parent_col))
        suffix = f"  (+{n_children} sub)" if n_children else ""
        print(f"{i + 1:<4} | {dt:<12} | {s['model']:<20} | {title}{suffix}")

    print("-" * 80)

    print(
        "\nEnter the numbers of the sessions you want to export (comma-separated, e.g., '1, 3, 4')"
    )
    print("Or type 'all' to export everything, or 'q' to quit.")

    choice = input("\nYour choice: ").strip().lower()

    if choice == "q":
        print("Exiting.")
        sys.exit(0)

    selected_sessions = []
    if choice == "all":
        selected_sessions = sessions
    else:
        try:
            indices = [int(x.strip()) - 1 for x in choice.split(",")]
            selected_sessions = [
                sessions[i] for i in indices if 0 <= i < len(sessions)
            ]
        except ValueError:
            print("Invalid input. Please enter numbers separated by commas.")
            sys.exit(1)

    if not selected_sessions:
        print("No valid sessions selected. Exiting.")
        sys.exit(0)

    print(f"\nExtracting trajectories for {len(selected_sessions)} session(s)...\n")

    output_dir = os.path.join("trajectories", "opencode-trajectories")
    os.makedirs(output_dir, exist_ok=True)

    for s in selected_sessions:
        messages = fetch_messages(conn, s["session_id"])
        rollout = build_rollout(messages)

        child_exports = resolve_children(
            conn, s["session_id"], rollout, parent_col
        )

        dt = datetime.fromtimestamp(s["time_created"] / 1000).strftime("%Y-%m-%d")
        task = _sanitize_filename(s["title"])
        model = _sanitize_filename(s["model"])
        filename = os.path.join(output_dir, f"{model}-{task}-{dt}.json")

        total_turns = len(rollout)
        tool_calls = sum(len(t.get("tool_calls", [])) for t in rollout)

        export_data = {
            "schema_version": TRAJECTORY_SCHEMA_VERSION,
            "session_id": s["session_id"],
            "model": s["model"],
            "date": dt,
            "title": s["title"],
            "cwd": s["directory"],
            "summary": {
                "turns": total_turns,
                "tool_calls": tool_calls,
                "lines_added": s["summary_additions"] or 0,
                "lines_deleted": s["summary_deletions"] or 0,
                "files_changed": s["summary_files"] or 0,
            },
            "rollout": rollout,
        }

        if child_exports:
            export_data["child_sessions"] = child_exports

        with open(filename, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2)

        child_label = f", {len(child_exports)} child session(s)" if child_exports else ""
        print(
            f"  Saved: {filename} ({total_turns} turns, {tool_calls} tool calls{child_label})"
        )

    print("\nExport complete!\n")
    conn.close()


if __name__ == "__main__":
    main()
