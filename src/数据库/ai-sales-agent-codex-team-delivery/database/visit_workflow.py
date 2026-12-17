"""接收一条内置商机的新增跟进，运行分析并保存结果。"""

import json
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from database.analysis_storage import (
    load_latest_analysis,
    load_latest_risk_snapshot,
    list_events,
    save_event,
    save_prediction_report,
    save_risk_snapshot,
)
from agent_b.outcome_agent import LLMError, validate_risk_snapshot
from agent_b.strategy_agent import generate_prediction_strategy_report


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "feature.schema.json"
EVENT_SCHEMA = Draft202012Validator(
    json.loads(SCHEMA_PATH.read_text(encoding="utf-8")),
    format_checker=FormatChecker(),
)


class VisitAnalysisError(RuntimeError):
    """跟进已保存，分析尚未完成。"""


def request_agent_a_snapshot(agent_a_url, event, *, register=False):
    case_id, seq = event["case_id"], event["seq"]
    path = "/api/cases" if register else f"/api/cases/{quote(case_id, safe='')}/frames"
    payload = {"case_id": case_id, "first_visit": event} if register else event
    request = Request(
        f"{agent_a_url.rstrip('/')}{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            snapshot = json.load(response)
        validate_risk_snapshot(snapshot, allow_gold=False)
        if (snapshot["case_id"], snapshot["seq"]) != (case_id, seq):
            raise ValueError("Agent A 返回了其他跟进的风险快照")
    except (URLError, TimeoutError, UnicodeError, ValueError, ValidationError) as error:
        raise VisitAnalysisError(f"Agent A 未返回 {case_id}/{seq} 的可用快照") from error
    return snapshot


def restore_agent_a_history(connect_database, agent_a_url):
    """把数据库中晚于 Agent A 内存进度的跟进补回去。"""
    from database.opportunity_storage import list_opportunities

    try:
        with urlopen(f"{agent_a_url.rstrip('/')}/api/cases", timeout=10) as response:
            cases = json.load(response)["cases"]
        if not isinstance(cases, list):
            raise ValueError("Agent A 商机列表格式异常")
        latest_by_case = {}
        for case in cases:
            case_id, latest_seq = case["case_id"], case["latest_seq"]
            if not isinstance(case_id, str) or type(latest_seq) is not int or latest_seq < 1:
                raise ValueError("Agent A 商机进度格式异常")
            latest_by_case[case_id] = latest_seq
    except (URLError, TimeoutError, UnicodeError, ValueError, TypeError, KeyError) as error:
        raise VisitAnalysisError("无法读取 Agent A 的商机进度，请检查服务") from error

    with connect_database() as connection:
        for opportunity in list_opportunities(connection):
            case_id = opportunity["case_id"]
            if (case_id.startswith("custom_db_") and case_id not in latest_by_case
                    and load_latest_risk_snapshot(connection, case_id, 1)):
                latest_by_case[case_id] = 0

    restored = {}
    for case_id, original_seq in latest_by_case.items():
        with connect_database() as connection:
            events = list_events(connection, case_id)
        pending = [event for event in events if event["seq"] > original_seq]
        for expected, event in enumerate(pending, original_seq + 1):
            if event["seq"] != expected:
                raise VisitAnalysisError(f"{case_id} 缺少第 {expected} 条跟进，无法按顺序恢复")
        for event in pending:
            snapshot = request_agent_a_snapshot(
                agent_a_url, event, register=original_seq == 0 and event["seq"] == 1,
            )
            with connect_database() as connection:
                if load_latest_risk_snapshot(connection, case_id, event["seq"]) is None:
                    save_risk_snapshot(connection, snapshot)
        if pending:
            restored[case_id] = (pending[0]["seq"], pending[-1]["seq"])
    return restored


def validate_visit(event):
    EVENT_SCHEMA.validate(event)
    if event["seq"] > 2_147_483_647 or event["after_visit"] > 2_147_483_647:
        raise ValueError("跟进序号超出范围")
    if any(not isinstance(item, dict) or not isinstance(item.get("evidence"), str)
           or not item["evidence"].strip() for item in event["changes"]):
        raise ValueError("每条变更都需要证据原文")


def submit_visit(connect_database, agent_a_url, case_id, event):
    from database.opportunity_storage import opportunity_visit

    validate_visit(event)
    if event["case_id"] != case_id:
        raise ValueError("请求路径与跟进中的商机编号不一致")
    with connect_database() as connection:
        if case_id.startswith("custom_db_"):
            previous_seq = event["seq"] - 1
            if previous_seq < 1 or opportunity_visit(connection, case_id, previous_seq) is None:
                raise ValueError("请从上一条已保存的拜访继续追加")
            if load_latest_risk_snapshot(connection, case_id, previous_seq) is None:
                raise ValueError("请先完成上一条拜访的风险分析")
        save_event(connection, event)
    return analyze_saved_visit(connect_database, agent_a_url, event)


def analyze_saved_visit(connect_database, agent_a_url, event, *, register=False):
    case_id, seq = event["case_id"], event["seq"]
    with connect_database() as connection:
        complete = load_latest_analysis(connection, case_id, seq)
        if complete is not None:
            return complete
        existing_risk = load_latest_risk_snapshot(connection, case_id, seq)

    if existing_risk is None:
        snapshot = request_agent_a_snapshot(agent_a_url, event, register=register)
        with connect_database() as connection:
            snapshot_id = save_risk_snapshot(connection, snapshot)
    else:
        snapshot_id, snapshot = existing_risk

    try:
        report = generate_prediction_strategy_report(snapshot)
    except (LLMError, ValueError, ValidationError) as error:
        raise VisitAnalysisError("Agent B 未生成可用报告，可以重试同一条跟进") from error
    with connect_database() as connection:
        ids = save_prediction_report(connection, snapshot_id, snapshot, report)
    return {**ids, "snapshot": snapshot, "report": report}
