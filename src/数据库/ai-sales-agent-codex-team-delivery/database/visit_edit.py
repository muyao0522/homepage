"""编辑 / 删除已保存的拜访；分析记录整体失效，由重放流程重建。"""
from __future__ import annotations

from psycopg.types.json import Jsonb

from database.reanalysis import clear_analyses, renumber_after_delete


def update_visit(connection, case_id: str, seq: int, event: dict) -> dict:
    if not isinstance(event, dict):
        raise ValueError("请求体必须是 JSON 对象")
    if event.get("case_id") != case_id or event.get("seq") != seq:
        raise ValueError("跟进记录的 case_id / seq 必须与路径一致")
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE public.opportunity_events
            SET after_visit = %s, event_date = %s, stage_before = %s, stage_after = %s,
                stage_changed = %s, changes = %s, new_facts = %s, cadence = %s
            WHERE case_id = %s AND seq = %s
            """,
            (
                event["after_visit"],
                event["date"],
                event["stage_before"],
                event["stage_after"],
                event.get("changed", event.get("stage_changed")),
                Jsonb(event["changes"]),
                Jsonb(event["new_facts"]),
                Jsonb(event["cadence"]),
                case_id,
                seq,
            ),
        )
        if cursor.rowcount == 0:
            raise ValueError("该拜访不存在")
        # 内容变了，整条分析链都要重建
        clear_analyses(connection, case_id)
    return {"case_id": case_id, "seq": seq, "analysis_status": "pending"}


def delete_visit(connection, case_id: str, seq: int) -> dict:
    remaining = renumber_after_delete(connection, case_id, seq)
    return {"case_id": case_id, "seq": seq, "deleted": True, "remaining": remaining}
