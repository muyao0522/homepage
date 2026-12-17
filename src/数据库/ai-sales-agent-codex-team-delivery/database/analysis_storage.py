"""商机跟进与分析结果的 PostgreSQL 读写。"""

from datetime import date


def save_event(connection, event):
    from psycopg.types.json import Jsonb

    event_values = (
        event["case_id"], event["seq"], event["after_visit"],
        date.fromisoformat(event["date"]), event["stage_before"], event["stage_after"],
        event["stage_changed"], event["changes"], event["new_facts"], event["cadence"],
    )
    key = event_values[:2]
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.opportunity_events (
                case_id, seq, after_visit, event_date, stage_before, stage_after,
                stage_changed, changes, new_facts, cadence
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (case_id, seq) DO NOTHING
            RETURNING case_id
            """,
            (*event_values[:7], *(Jsonb(value) for value in event_values[7:])),
        )
        if cursor.fetchone() is None:
            cursor.execute(
                """
                SELECT case_id, seq, after_visit, event_date, stage_before, stage_after,
                       stage_changed, changes, new_facts, cadence
                FROM public.opportunity_events
                WHERE case_id = %s AND seq = %s
                """,
                key,
            )
            if cursor.fetchone() != event_values:
                raise ValueError(f"数据库中的事件 {key} 与输入内容不同，请先核对原始记录")


def save_risk_snapshot(connection, snapshot):
    from psycopg.types.json import Jsonb

    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.risk_snapshots (case_id, seq, snapshot)
            VALUES (%s, %s, %s) RETURNING snapshot_id
            """,
            (snapshot["case_id"], snapshot["seq"], Jsonb(snapshot)),
        )
        return cursor.fetchone()[0]


def load_latest_risk_snapshot(connection, case_id, seq):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT snapshot_id, snapshot FROM public.risk_snapshots
            WHERE case_id = %s AND seq = %s
            ORDER BY snapshot_id DESC LIMIT 1
            """,
            (case_id, seq),
        )
        return cursor.fetchone()


def save_analysis(connection, event, snapshot, report):
    # 保留原试跑入口的完整事务。
    if (snapshot["case_id"], snapshot["seq"]) != (event["case_id"], event["seq"]):
        raise ValueError("跟进事件与风险快照的编号必须一致")
    with connection.transaction():
        save_event(connection, event)
        snapshot_id = save_risk_snapshot(connection, snapshot)
        return save_prediction_report(connection, snapshot_id, snapshot, report)


def save_prediction_report(connection, snapshot_id, snapshot, report):
    from psycopg.types.json import Jsonb

    key = (snapshot["case_id"], snapshot["seq"])
    outcome = report["outcome"]
    if any((item["case_id"], item["seq"]) != key for item in (report, outcome)):
        raise ValueError("跟进事件、风险快照及预测报告的编号必须一致")
    details = {
        field: value for field, value in outcome.items()
        if field not in {"case_id", "seq", "pred_outcome", "prob_win"}
    }

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.outcome_predictions (snapshot_id, pred_outcome, prob_win, details)
            VALUES (%s, %s, %s, %s) RETURNING prediction_id
            """,
            (snapshot_id, outcome["pred_outcome"], outcome["prob_win"], Jsonb(details)),
        )
        prediction_id = cursor.fetchone()[0]
        cursor.execute(
            """
            INSERT INTO public.strategy_reports (prediction_id, report)
            VALUES (%s, %s) RETURNING strategy_id
            """,
            (prediction_id, Jsonb(report)),
        )
        strategy_id = cursor.fetchone()[0]
    return {"snapshot_id": snapshot_id, "prediction_id": prediction_id, "strategy_id": strategy_id}


def load_latest_analysis(connection, case_id, seq):
    """返回指定跟进最近写入的完整分析，以及对应的三个记录编号。"""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT r.snapshot_id, p.prediction_id, s.strategy_id, r.snapshot, s.report
            FROM public.risk_snapshots AS r
            JOIN public.outcome_predictions AS p USING (snapshot_id)
            JOIN public.strategy_reports AS s USING (prediction_id)
            WHERE r.case_id = %s AND r.seq = %s
            ORDER BY s.strategy_id DESC
            LIMIT 1
            """,
            (case_id, seq),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    snapshot_id, prediction_id, strategy_id, snapshot, report = row
    return {
        "snapshot_id": snapshot_id,
        "prediction_id": prediction_id,
        "strategy_id": strategy_id,
        "snapshot": snapshot,
        "report": report,
    }


def list_events(connection, case_id):
    from psycopg.rows import dict_row

    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT case_id, seq, after_visit, event_date AS date, stage_before, stage_after,
                   stage_changed, changes, new_facts, cadence
            FROM public.opportunity_events
            WHERE case_id = %s
            ORDER BY seq
            """,
            (case_id,),
        )
        return [dict(row, date=row["date"].isoformat()) for row in cursor]
