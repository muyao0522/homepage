# -*- coding: utf-8 -*-
"""在交付包 `database.analysis_storage` 之上加「判定版本」：只追加，不删除。

交付包原有函数没有版本概念（`save_risk_snapshot` 只写 snapshot）。
这里保持它们的写入语义，只是多一列 `judge_version`，并提供按版本回读。
"""
from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from database.analysis_storage import save_event, save_prediction_report


def save_risk_snapshot(connection, snapshot: dict, judge_version: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.risk_snapshots (case_id, seq, snapshot, judge_version)
            VALUES (%s, %s, %s, %s) RETURNING snapshot_id
            """,
            (snapshot["case_id"], snapshot["seq"], Jsonb(snapshot), judge_version),
        )
        return cursor.fetchone()[0]


def save_analysis(connection, event: dict, snapshot: dict, report: dict, judge_version: str) -> dict:
    """写一条拜访的完整分析（事件 + 快照 + 预测 + 策略），带上版本。"""
    if (snapshot["case_id"], snapshot["seq"]) != (event["case_id"], event["seq"]):
        raise ValueError("跟进事件与风险快照的编号必须一致")
    with connection.transaction():
        save_event(connection, event)
        snapshot_id = save_risk_snapshot(connection, snapshot, judge_version)
        return save_prediction_report(connection, snapshot_id, snapshot, report)


def load_analysis(connection, case_id: str, seq: int, judge_version: str | None = None) -> dict | None:
    """回读某帧的分析；给了 judge_version 就取该版本，否则取最新版本。"""
    sql = """
        SELECT r.snapshot_id, p.prediction_id, s.strategy_id, r.judge_version, r.snapshot, s.report
        FROM public.risk_snapshots AS r
        JOIN public.outcome_predictions AS p USING (snapshot_id)
        JOIN public.strategy_reports AS s USING (prediction_id)
        WHERE r.case_id = %s AND r.seq = %s
    """
    params: list[Any] = [case_id, seq]
    if judge_version:
        sql += " AND r.judge_version = %s"
        params.append(judge_version)
    sql += " ORDER BY s.strategy_id DESC LIMIT 1"
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    if row is None:
        return None
    snapshot_id, prediction_id, strategy_id, version, snapshot, report = row
    return {
        "snapshot_id": snapshot_id,
        "prediction_id": prediction_id,
        "strategy_id": strategy_id,
        "judge_version": version,
        "snapshot": snapshot,
        "report": report,
    }


def version_counts(connection, case_id: str) -> dict[str, int]:
    """该案例每个判定版本各有多少条快照。"""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT judge_version, count(*)
            FROM public.risk_snapshots
            WHERE case_id = %s
            GROUP BY judge_version ORDER BY judge_version
            """,
            (case_id,),
        )
        return {row[0]: row[1] for row in cursor}
