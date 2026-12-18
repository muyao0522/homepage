"""保存前端创建的商机和首条跟进。"""

import re

from psycopg.rows import dict_row

from database.analysis_storage import list_events, save_event
from database.visit_workflow import validate_visit


def create_opportunity(connection, payload):
    if not isinstance(payload, dict):
        raise ValueError("商机请求必须是 JSON 对象")
    event = payload.get("first_visit")
    validate_visit(event)
    case_id = event["case_id"]
    if not re.fullmatch(r"custom_db_[A-Za-z0-9_-]{1,80}", case_id):
        raise ValueError("商机编号必须以 custom_db_ 开头，且只包含字母、数字、下划线或连字符")
    if (event["seq"], event["after_visit"]) != (1, 1):
        raise ValueError("新商机的首条跟进编号必须为 1")

    display_name = payload.get("display_name")
    customer = payload.get("customer", "")
    if not isinstance(display_name, str) or not 1 <= len(display_name.strip()) <= 120:
        raise ValueError("商机名称须为 1 至 120 个字符")
    if not isinstance(customer, str) or len(customer.strip()) > 120:
        raise ValueError("客户名称最多 120 个字符")
    values = (case_id, display_name.strip(), customer.strip())

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.opportunities (case_id, display_name, customer)
            VALUES (%s, %s, %s)
            ON CONFLICT (case_id) DO NOTHING
            RETURNING display_name, customer
            """,
            values,
        )
        if cursor.fetchone() is None:
            cursor.execute(
                "SELECT display_name, customer FROM public.opportunities WHERE case_id = %s",
                (case_id,),
            )
            if cursor.fetchone() != values[1:]:
                raise ValueError("该商机编号已存在，请使用新的编号")
        save_event(connection, event)
    return {"case_id": case_id, "analysis_status": "pending"}


def list_opportunities(connection):
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT o.case_id, o.display_name, o.customer, count(*) AS seq_count,
                   min(e.event_date) AS first_date, max(e.event_date) AS last_date,
                   (array_agg(e.stage_after ORDER BY e.seq DESC))[1] AS latest_stage
            FROM public.opportunities AS o
            JOIN public.opportunity_events AS e USING (case_id)
            GROUP BY o.case_id
            ORDER BY o.created_at DESC, o.case_id
            """
        )
        return [
            dict(row, first_date=row["first_date"].isoformat(), last_date=row["last_date"].isoformat())
            for row in cursor
        ]


def opportunity_visit(connection, case_id, seq):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM public.opportunities WHERE case_id = %s", (case_id,))
        if cursor.fetchone() is None:
            return None
    return next((event for event in list_events(connection, case_id) if event["seq"] == seq), None)

def update_opportunity(connection, case_id, payload):
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    display_name = payload.get("display_name")
    customer = payload.get("customer", "")
    if not isinstance(display_name, str) or not 1 <= len(display_name.strip()) <= 120:
        raise ValueError("商机名称须为 1 至 120 个字符")
    if not isinstance(customer, str) or len(customer.strip()) > 120:
        raise ValueError("客户名称最多 120 个字符")
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE public.opportunities SET display_name = %s, customer = %s WHERE case_id = %s",
            (display_name.strip(), customer.strip(), case_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("商机不存在")
    return {"case_id": case_id, "display_name": display_name.strip(), "customer": customer.strip()}


def delete_opportunity(connection, case_id):
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM public.opportunities WHERE case_id = %s", (case_id,))
        if cursor.fetchone() is None:
            raise ValueError("商机不存在")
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
        cursor.execute("DELETE FROM public.opportunity_events WHERE case_id = %s", (case_id,))
        cursor.execute("DELETE FROM public.opportunities WHERE case_id = %s", (case_id,))
    return {"case_id": case_id, "deleted": True}
