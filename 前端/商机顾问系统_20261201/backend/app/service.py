import json
import threading
import uuid
from datetime import date, datetime
from typing import Any

from . import db, pg_sync
from .agents import (
    call_agent_a,
    call_agent_b,
    fallback_outcome,
    fallback_snapshot,
    outcome_card,
    risk_card,
)
from .llm_extractor import extract_fields_smart

WRITE_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def new_case_id() -> str:
    return f"custom_db_{date.today():%Y%m%d}_{uuid.uuid4().hex[:4]}"


def session_to_dict(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "caseId": row["case_id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "pinned": bool(row["pinned"]),
        "unread": bool(row["unread"]),
    }


def message_to_dict(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "sessionId": row["session_id"],
        "role": row["role"],
        "type": row["type"],
        "content": row["content"],
        "payload": json.loads(row["payload"]) if row["payload"] else None,
        "createdAt": row["created_at"],
    }


def feature_to_dict(row) -> dict[str, Any]:
    return {
        "case_id": row["case_id"],
        "seq": row["seq"],
        "after_visit": row["after_visit"],
        "date": row["date"],
        "stage_before": row["stage_before"],
        "stage_after": row["stage_after"],
        "stage_changed": bool(row["stage_changed"]),
        "changes": json.loads(row["changes"]),
        "new_facts": json.loads(row["new_facts"]),
        "cadence": json.loads(row["cadence"]),
    }


def create_session(title: str = "新对话") -> dict[str, Any]:
    now = now_iso()
    session_id = new_id("chat")
    with db.db() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, case_id, created_at, updated_at, pinned, unread)"
            " VALUES (?, ?, NULL, ?, ?, 0, 0)",
            (session_id, title or "新对话", now, now),
        )
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return session_to_dict(row)


def list_sessions() -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY pinned DESC, updated_at DESC"
        ).fetchall()
    return [session_to_dict(row) for row in rows]


def get_session(session_id: str) -> dict[str, Any] | None:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return session_to_dict(row) if row else None


def update_session(
    session_id: str,
    title: str | None = None,
    case_id: str | None = None,
    pinned: bool | None = None,
) -> dict[str, Any] | None:
    fields: list[str] = []
    values: list[Any] = []
    if title is not None:
        fields.append("title = ?")
        values.append(title)
    if case_id is not None:
        fields.append("case_id = ?")
        values.append(case_id)
    if pinned is not None:
        fields.append("pinned = ?")
        values.append(1 if pinned else 0)
    if not fields:
        return get_session(session_id)
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(session_id)
    with db.db() as conn:
        conn.execute(f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?", values)
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return session_to_dict(row) if row else None


def delete_session(session_id: str) -> None:
    with db.db() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def list_messages(session_id: str) -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at, rowid",
            (session_id,),
        ).fetchall()
    return [message_to_dict(row) for row in rows]


def clear_messages(session_id: str) -> None:
    with db.db() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))


def add_message(
    session_id: str,
    role: str,
    message_type: str,
    content: str | None = None,
    payload: dict[str, Any] | None = None,
    client_message_id: str | None = None,
) -> dict[str, Any]:
    message_id = new_id("msg")
    created = now_iso()
    with db.db() as conn:
        conn.execute(
            "INSERT INTO messages"
            " (id, session_id, role, type, content, payload, client_message_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                message_id,
                session_id,
                role,
                message_type,
                content,
                json.dumps(payload, ensure_ascii=False) if payload is not None else None,
                client_message_id,
                created,
            ),
        )
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (created, session_id))
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    return message_to_dict(row)


def create_opportunity(case_id: str, display_name: str, customer: str) -> None:
    now = now_iso()
    with db.db() as conn:
        conn.execute(
            "INSERT INTO opportunities (case_id, display_name, customer, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (case_id, display_name, customer, now, now),
        )


def get_opportunity(case_id: str) -> dict[str, Any] | None:
    with db.db() as conn:
        row = conn.execute(
            "SELECT * FROM opportunities WHERE case_id = ?", (case_id,)
        ).fetchone()
    return dict(row) if row else None


def find_opportunities(text: str) -> list[dict[str, Any]]:
    lowered = text.lower()
    with db.db() as conn:
        rows = conn.execute("SELECT * FROM opportunities").fetchall()
    matches: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        name = (item.get("display_name") or "").lower()
        customer = (item.get("customer") or "").lower()
        if name and name in lowered:
            matches.append(item)
        elif customer and customer != "待补充" and customer in lowered:
            matches.append(item)
    return matches


def list_opportunity_options(limit: int = 20) -> list[dict[str, Any]]:
    """给抽取模型提供候选商机，避免把“又去了趟”误判成新建。"""
    with db.db() as conn:
        rows = conn.execute(
            "SELECT case_id, display_name, customer FROM opportunities"
            " ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {"caseId": row["case_id"], "displayName": row["display_name"], "customer": row["customer"]}
        for row in rows
    ]


def extraction_history(session_id: str, limit: int = 8) -> list[dict[str, str]]:
    messages = [item for item in list_messages(session_id) if item.get("content")][-limit:]
    return [
        {"role": item["role"], "content": str(item["content"])[:300]}
        for item in messages
    ]


def list_visits(case_id: str) -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM visits WHERE case_id = ? ORDER BY seq", (case_id,)
        ).fetchall()
    return [feature_to_dict(row) for row in rows]


def insert_visit(feature: dict[str, Any]) -> None:
    with db.db() as conn:
        conn.execute(
            "INSERT INTO visits"
            " (case_id, seq, after_visit, date, stage_before, stage_after, stage_changed,"
            "  changes, new_facts, cadence)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                feature["case_id"],
                feature["seq"],
                feature["after_visit"],
                feature["date"],
                feature["stage_before"],
                feature["stage_after"],
                1 if feature["stage_changed"] else 0,
                json.dumps(feature["changes"], ensure_ascii=False),
                json.dumps(feature["new_facts"], ensure_ascii=False),
                json.dumps(feature["cadence"], ensure_ascii=False),
            ),
        )


def build_cadence(
    visits: list[dict[str, Any]],
    new_date: str,
    changes: list[dict[str, Any]],
) -> dict[str, int]:
    if not visits:
        return {
            "days_since_last_change": 0,
            "days_since_first": 0,
            "changes_count": len(changes),
        }
    first_date = date.fromisoformat(visits[0]["date"])
    last_date = date.fromisoformat(visits[-1]["date"])
    current = date.fromisoformat(new_date)
    days_since_first = max(0, (current - first_date).days)
    if changes:
        days_since_last_change = 0
    else:
        previous = int(visits[-1]["cadence"].get("days_since_last_change", 0))
        days_since_last_change = previous + max(0, (current - last_date).days)
    return {
        "days_since_last_change": days_since_last_change,
        "days_since_first": days_since_first,
        "changes_count": len(changes),
    }


def save_snapshot(snapshot: dict[str, Any]) -> None:
    with db.db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO snapshots (case_id, seq, snapshot) VALUES (?, ?, ?)",
            (
                snapshot["case_id"],
                snapshot["seq"],
                json.dumps(snapshot, ensure_ascii=False),
            ),
        )


def get_snapshot(case_id: str, seq: int) -> dict[str, Any] | None:
    with db.db() as conn:
        row = conn.execute(
            "SELECT snapshot FROM snapshots WHERE case_id = ? AND seq = ?",
            (case_id, seq),
        ).fetchone()
    return json.loads(row["snapshot"]) if row else None


def list_snapshots(case_id: str) -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT snapshot FROM snapshots WHERE case_id = ? ORDER BY seq", (case_id,)
        ).fetchall()
    return [json.loads(row["snapshot"]) for row in rows]


def list_outcomes(case_id: str) -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT outcome FROM outcomes WHERE case_id = ? ORDER BY seq", (case_id,)
        ).fetchall()
    return [json.loads(row["outcome"]) for row in rows]


def save_outcome(
    case_id: str,
    seq: int,
    outcome: dict[str, Any],
    strategy: dict[str, Any] | None,
) -> None:
    with db.db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO outcomes (case_id, seq, outcome, strategy)"
            " VALUES (?, ?, ?, ?)",
            (
                case_id,
                seq,
                json.dumps(outcome, ensure_ascii=False),
                json.dumps(strategy, ensure_ascii=False) if strategy else None,
            ),
        )


def list_cases() -> list[dict[str, Any]]:
    with db.db() as conn:
        opportunities = conn.execute(
            "SELECT * FROM opportunities ORDER BY updated_at DESC"
        ).fetchall()
        cases: list[dict[str, Any]] = []
        for opportunity in opportunities:
            visits = conn.execute(
                "SELECT * FROM visits WHERE case_id = ? ORDER BY seq",
                (opportunity["case_id"],),
            ).fetchall()
            if not visits:
                continue
            first = feature_to_dict(visits[0])
            last = feature_to_dict(visits[-1])
            cases.append(
                {
                    "caseId": opportunity["case_id"],
                    "split": "custom",
                    "isCustom": False,
                    "seqCount": len(visits),
                    "firstDate": first["date"],
                    "lastDate": last["date"],
                    "latestStage": last["stage_after"],
                    "hasLabels": False,
                    "displayName": opportunity["display_name"],
                    "customer": opportunity["customer"],
                }
            )
    return cases


def get_features(case_id: str) -> list[dict[str, Any]]:
    return list_visits(case_id)


def process_message(
    session_id: str,
    text: str,
    client_message_id: str | None = None,
) -> dict[str, Any]:
    with WRITE_LOCK:
        session = get_session(session_id)
        if not session:
            raise KeyError("SESSION_NOT_FOUND")

        if client_message_id:
            with db.db() as conn:
                existing = conn.execute(
                    "SELECT id FROM messages"
                    " WHERE session_id = ? AND client_message_id = ? AND role = 'user'",
                    (session_id, client_message_id),
                ).fetchone()
            if existing:
                return {
                    "session": get_session(session_id),
                    "messages": list_messages(session_id),
                }

        clean = text.strip()
        if not clean:
            raise ValueError("EMPTY_MESSAGE")

        add_message(
            session_id,
            "user",
            "user_text",
            content=clean,
            client_message_id=client_message_id,
        )

        visits = list_visits(session["caseId"]) if session.get("caseId") else []
        current_stage = visits[-1]["stage_after"] if visits else "需求确认"
        bound = get_opportunity(session["caseId"]) if session.get("caseId") else None
        context = {
            "boundCase": (
                {
                    "caseId": bound["case_id"],
                    "displayName": bound["display_name"],
                    "customer": bound["customer"],
                }
                if bound
                else None
            ),
            "candidates": list_opportunity_options(),
            "history": extraction_history(session_id),
        }
        draft = extract_fields_smart(clean, current_stage, context)

        target_case: dict[str, Any] | None = None
        if draft["wantsVisit"]:
            target_id = draft.get("targetCaseId")
            if target_id:
                target_case = get_opportunity(target_id)
            if target_case is None and session.get("caseId"):
                target_case = get_opportunity(session["caseId"])
            if target_case is None:
                candidates = find_opportunities(clean)
                if len(candidates) == 1:
                    target_case = candidates[0]
                elif len(candidates) > 1:
                    names = "、".join(item["display_name"] for item in candidates)
                    add_message(
                        session_id,
                        "assistant",
                        "clarification_card",
                        payload={"questions": [f"匹配到多个商机：{names}，请明确是哪一个。"]},
                    )
                    return {
                        "session": get_session(session_id),
                        "messages": list_messages(session_id),
                    }
                else:
                    add_message(
                        session_id,
                        "assistant",
                        "clarification_card",
                        payload={
                            "questions": [
                                "没有找到要追加的商机。请先告诉我商机名称，或直接新建商机。"
                            ]
                        },
                    )
                    return {
                        "session": get_session(session_id),
                        "messages": list_messages(session_id),
                    }

        questions = list(
            dict.fromkeys([*(draft.get("missing") or []), *(draft.get("clarification") or [])])
        )
        if draft.get("needsConfirmation") and not questions:
            names = "、".join(
                item["displayName"]
                for item in context["candidates"][:5]
                if item.get("displayName")
            )
            suffix = f"候选商机：{names}。" if names else ""
            questions = [f"请确认这条记录是新建商机，还是给已有商机追加拜访？{suffix}"]
        if questions:
            add_message(
                session_id,
                "assistant",
                "extraction_card",
                payload={**draft, "mock": False, "source": draft.get("source", "rules")},
            )
            add_message(
                session_id,
                "assistant",
                "clarification_card",
                payload={"questions": questions},
            )
            return {
                "session": get_session(session_id),
                "messages": list_messages(session_id),
            }

        if draft["wantsVisit"] and target_case:
            case_id = target_case["case_id"]
            visits = list_visits(case_id)
            latest = visits[-1] if visits else None
            seq = (latest["seq"] if latest else 0) + 1
            after_visit = (latest["after_visit"] if latest else 0) + 1
            stage_before = latest["stage_after"] if latest else "需求确认"
            stage_after = (
                draft["stageAfter"]
                if draft["stageAfter"] != "需求确认"
                else stage_before
            )
            display_name = target_case["display_name"]
            customer = target_case["customer"]
            action = "appended_visit"
            visit_no: int | None = after_visit
        else:
            case_id = new_case_id()
            display_name = draft["displayName"]
            customer = draft["customer"]
            create_opportunity(case_id, display_name, customer)
            visits = []
            seq = 1
            after_visit = 1
            stage_before = "需求确认"
            stage_after = draft["stageAfter"]
            action = "created_opportunity"
            visit_no = None

        feature = {
            "case_id": case_id,
            "seq": seq,
            "after_visit": after_visit,
            "date": draft["date"],
            "stage_before": stage_before,
            "stage_after": stage_after,
            "stage_changed": stage_before != stage_after,
            "changes": draft["changes"],
            "new_facts": draft["newFacts"],
            "cadence": build_cadence(visits, draft["date"], draft["changes"]),
        }
        insert_visit(feature)

        add_message(
            session_id,
            "assistant",
            "extraction_card",
            payload={
                **draft,
                "intent": "new_visit" if draft["wantsVisit"] else "new_opportunity",
                "displayName": display_name,
                "customer": customer,
                "stageBefore": stage_before,
                "stageAfter": stage_after,
                "mock": False,
                "source": draft.get("source", "rules"),
                "confidence": draft.get("confidence"),
            },
        )

        # 新商机要先在 Agent A 注册首条跟进，之后才能按 frames 追加
        agent_a = call_agent_a(case_id, feature, register=(action == "created_opportunity"))
        snapshot = (
            agent_a
            if agent_a
            else fallback_snapshot(case_id, feature, draft["mentionedRisks"])
        )
        snapshot.setdefault("case_id", case_id)
        snapshot.setdefault("seq", seq)
        save_snapshot(snapshot)
        add_message(
            session_id,
            "assistant",
            "risk_card",
            payload=risk_card(snapshot, mock=agent_a is None),
        )

        agent_b = call_agent_b(snapshot) if agent_a else None
        if agent_b:
            outcome = (
                agent_b.get("outcome")
                if isinstance(agent_b.get("outcome"), dict)
                else agent_b
            )
            strategy = (
                agent_b.get("strategy")
                if isinstance(agent_b.get("strategy"), dict)
                else None
            )
        else:
            outcome = fallback_outcome(snapshot)
            strategy = None
        save_outcome(case_id, seq, outcome, strategy)
        # 数据库是基准：对话产生的商机/拜访/快照/结局/策略同步写 PostgreSQL
        db_synced = pg_sync.sync_visit(case_id, display_name, customer, feature, snapshot) if agent_a else None
        add_message(
            session_id,
            "assistant",
            "outcome_card",
            payload=outcome_card(outcome, mock=agent_b is None),
        )

        add_message(
            session_id,
            "assistant",
            "notification_card",
            payload={
                "action": action,
                "caseId": case_id,
                "displayName": display_name,
                "visitNo": visit_no,
                "seq": seq,
                "detailUrl": f"/opportunities/{case_id}/risks?at={seq}",
                "mock": False,
                "dbSynced": bool(db_synced),
                "dbVersion": (db_synced or {}).get("judge_version"),
            },
        )

        update_session(
            session_id,
            title=display_name if session["title"] == "新对话" else None,
            case_id=case_id,
        )
        return {
            "session": get_session(session_id),
            "messages": list_messages(session_id),
        }
