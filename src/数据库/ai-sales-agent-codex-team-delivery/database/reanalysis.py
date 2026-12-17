"""按顺序把数据库中的跟进事件重放给 Agent A，并重建分析（快照 + 预测 + 策略）。"""
from __future__ import annotations

import json
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from database.analysis_storage import (
    list_events,
    save_event,
    save_prediction_report,
    save_risk_snapshot,
)


def clear_analyses(connection, case_id: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            DELETE FROM public.strategy_reports
            WHERE prediction_id IN (
                SELECT p.prediction_id FROM public.outcome_predictions AS p
                JOIN public.risk_snapshots AS r USING (snapshot_id)
                WHERE r.case_id = %s
            )
            """,
            (case_id,),
        )
        cursor.execute(
            """
            DELETE FROM public.outcome_predictions
            WHERE snapshot_id IN (SELECT snapshot_id FROM public.risk_snapshots WHERE case_id = %s)
            """,
            (case_id,),
        )
        cursor.execute("DELETE FROM public.risk_snapshots WHERE case_id = %s", (case_id,))


def _post_json(url: str, payload: dict, timeout: float) -> dict:
    request = Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _delete_case(agent_a_url: str, case_id: str) -> None:
    url = f"{agent_a_url.rstrip('/')}/api/cases/{quote(case_id, safe='')}"
    try:
        with urlopen(Request(url, method="DELETE"), timeout=10):
            pass
    except (URLError, TimeoutError, ValueError):
        pass


def replay_case(connect_database, agent_a_url: str, case_id: str, progress=None) -> dict:
    """重放整条轨迹；A 的每帧判定结果落库，B 的预测与策略一并生成。"""
    from agent_b.strategy_agent import generate_prediction_strategy_report

    with connect_database() as connection:
        events = list_events(connection, case_id)
    if not events:
        raise ValueError("该商机没有可重放的跟进")

    _delete_case(agent_a_url, case_id)
    with connect_database() as connection:
        with connection.transaction():
            clear_analyses(connection, case_id)

    base = agent_a_url.rstrip("/")
    encoded = quote(case_id, safe="")
    total = len(events)
    for index, event in enumerate(events):
        if event["seq"] == 1:
            snapshot = _post_json(
                f"{base}/api/cases",
                {"case_id": case_id, "first_visit": event},
                timeout=180,
            )
        else:
            snapshot = _post_json(
                f"{base}/api/cases/{encoded}/frames",
                event,
                timeout=180,
            )
        snapshot.pop("api_version", None)
        report = generate_prediction_strategy_report(snapshot)
        with connect_database() as connection:
            with connection.transaction():
                snapshot_id = save_risk_snapshot(connection, snapshot)
                save_prediction_report(connection, snapshot_id, snapshot, report)
        if progress is not None:
            progress(index + 1, total)
    return {"case_id": case_id, "rebuilt": total}


def renumber_after_delete(connection, case_id: str, seq: int) -> int:
    """删除任意一次拜访并把后续 seq 前移，返回剩余条数。"""
    events = list_events(connection, case_id)
    if not events:
        raise ValueError("商机不存在")
    if not any(event["seq"] == seq for event in events):
        raise ValueError("拜访不存在")
    remaining = [event for event in events if event["seq"] != seq]
    for index, event in enumerate(remaining, start=1):
        event["seq"] = index
        event["after_visit"] = index
    with connection.transaction(), connection.cursor() as cursor:
        clear_analyses(connection, case_id)
        cursor.execute(
            "DELETE FROM public.opportunity_events WHERE case_id = %s", (case_id,)
        )
        for event in remaining:
            save_event(connection, event)
    return len(remaining)
