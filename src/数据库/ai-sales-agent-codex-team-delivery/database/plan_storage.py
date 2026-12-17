"""拜访计划：与商机/拜访一起存 PostgreSQL。"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional

from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS public.visit_plans (
    id text PRIMARY KEY,
    case_id text NOT NULL REFERENCES public.opportunities(case_id) ON DELETE CASCADE,
    plan_date date NOT NULL,
    purpose text NOT NULL,
    status text NOT NULL CHECK (status IN ('planned', 'done', 'cancelled')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS visit_plans_case_idx ON public.visit_plans (case_id, plan_date);
"""

STATUSES = ("planned", "done", "cancelled")


def ensure_schema(connection) -> None:
    connection.execute(SCHEMA)


def _row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "caseId": row["case_id"],
        "displayName": row.get("display_name") or "",
        "customer": row.get("customer") or "",
        "planDate": row["plan_date"].isoformat(),
        "purpose": row["purpose"],
        "status": row["status"],
        "createdAt": row["created_at"].isoformat(),
        "updatedAt": row["updated_at"].isoformat(),
    }


def list_plans(connection) -> List[Dict[str, Any]]:
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT p.*, o.display_name, o.customer
            FROM public.visit_plans AS p
            JOIN public.opportunities AS o USING (case_id)
            ORDER BY p.plan_date, p.created_at
            """
        )
        return [_row(row) for row in cursor]


def _validate(payload: Dict[str, Any], partial: bool = False) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    result: Dict[str, Any] = {}
    if not partial or "caseId" in payload:
        case_id = str(payload.get("caseId") or "").strip()
        if not re.fullmatch(r"custom_db_[A-Za-z0-9_-]{1,80}", case_id):
            raise ValueError("caseId 必须是数据库中的商机编号")
        result["case_id"] = case_id
    if not partial or "planDate" in payload:
        plan_date = str(payload.get("planDate") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", plan_date):
            raise ValueError("planDate 必须是 YYYY-MM-DD")
        result["plan_date"] = plan_date
    if not partial or "purpose" in payload:
        purpose = str(payload.get("purpose") or "").strip()
        if not 1 <= len(purpose) <= 500:
            raise ValueError("purpose 长度须为 1-500 字")
        result["purpose"] = purpose
    if not partial or "status" in payload:
        status = str(payload.get("status") or "planned")
        if status not in STATUSES:
            raise ValueError("status 只能是 planned / done / cancelled")
        result["status"] = status
    return result


def create_plan(connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    values = _validate(payload)
    plan_id = f"plan_{uuid.uuid4().hex}"
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM public.opportunities WHERE case_id = %s", (values["case_id"],))
        if cursor.fetchone() is None:
            raise ValueError("商机不存在")
        cursor.execute(
            """
            INSERT INTO public.visit_plans (id, case_id, plan_date, purpose, status)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (plan_id, values["case_id"], values["plan_date"], values["purpose"], values["status"]),
        )
    return get_plan(connection, plan_id)  # type: ignore[return-value]


def get_plan(connection, plan_id: str) -> Optional[Dict[str, Any]]:
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT p.*, o.display_name, o.customer
            FROM public.visit_plans AS p
            JOIN public.opportunities AS o USING (case_id)
            WHERE p.id = %s
            """,
            (plan_id,),
        )
        row = cursor.fetchone()
        return _row(row) if row else None


def update_plan(connection, plan_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    values = _validate(payload, partial=True)
    if not values:
        plan = get_plan(connection, plan_id)
        if plan is None:
            raise ValueError("计划不存在")
        return plan
    fields = [f"{key} = %s" for key in values]
    params = list(values.values()) + [plan_id]
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE public.visit_plans SET {', '.join(fields)}, updated_at = now() WHERE id = %s",
            params,
        )
        if cursor.rowcount == 0:
            raise ValueError("计划不存在")
    return get_plan(connection, plan_id)  # type: ignore[return-value]


def delete_plan(connection, plan_id: str) -> Dict[str, Any]:
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM public.visit_plans WHERE id = %s", (plan_id,))
        if cursor.rowcount == 0:
            raise ValueError("计划不存在")
    return {"id": plan_id, "deleted": True}
