"""导入内置案例的输入和规则分析，可选迁移预览里的自建商机。"""

import argparse
import json
import os
import re
import sys
from getpass import getpass
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import psycopg

from database.analysis_storage import load_latest_analysis, save_analysis, save_event


ROOT = Path(__file__).resolve().parents[1]


def store_case(connection, case_id, name, customer, events, analyses):
    with connection.transaction():
        connection.execute(
            """
            INSERT INTO public.opportunities (case_id, display_name, customer)
            VALUES (%s, %s, %s) ON CONFLICT (case_id) DO NOTHING
            """,
            (case_id, name, customer),
        )
        added = 0
        for event in events:
            seq = event["seq"]
            save_event(connection, event)
            if load_latest_analysis(connection, case_id, seq) is not None:
                continue
            result = analyses(event)
            if result is not None:
                snapshot, report = result
                save_analysis(connection, event, snapshot, report)
                added += 1
        return added


def import_built_in(connection, agent_a_dir):
    # 本次历史回填使用项目已有的规则和模板。显式阻止模型请求。
    os.environ["OUTCOME_MODE"] = "rule"
    os.environ["STRATEGY_USE_LLM"] = "0"
    from agent_b.outcome_agent import validate_risk_snapshot
    from agent_b.strategy_agent import generate_prediction_strategy_report

    sys.path.insert(0, str(agent_a_dir))
    from src.service import RiskService
    from risk_judge import load_frozen

    splits = [ROOT / "01_训练集", ROOT / "02_学生测试集"]
    inputs = {
        file.parent.name for split in splits for file in split.glob("case_*/features.jsonl")
    }
    missing = inputs.difference(load_frozen())
    if missing:
        raise ValueError(f"以下内置案例没有本地风险判定：{', '.join(sorted(missing))}")
    service = RiskService(splits)
    if not inputs or set(service.cases) != inputs:
        raise ValueError("Agent A 加载的商机与学生包不一致")
    counts = {}
    for case_id, state in sorted(service.cases.items()):
        def analyze(event):
            snapshot = service.snapshot(case_id, event["seq"])
            validate_risk_snapshot(snapshot, allow_gold=False)
            report = generate_prediction_strategy_report(snapshot)
            return snapshot, report

        added = store_case(connection, case_id, case_id, "", state.rows, analyze)
        counts[case_id] = {"visits": len(state.rows), "new_analyses": added}
    return counts


def copy_preview_cases(connection, preview_url):
    from urllib.error import HTTPError

    from database.visit_workflow import EVENT_SCHEMA
    from agent_b.outcome_agent import validate_risk_snapshot
    from agent_b.strategy_agent import validate_prediction_strategy_report

    def get(path):
        with urlopen(preview_url.rstrip("/") + path, timeout=10) as response:
            body = json.load(response)
        if body.get("ok") is not True:
            raise ValueError(f"预览接口返回异常：{path}")
        return body["data"]

    counts = {}
    for entry in get("/api/opportunities"):
        case_id = entry["case_id"]
        if not re.fullmatch(r"custom_db_[A-Za-z0-9_-]{1,80}", case_id):
            continue
        path = f"/api/cases/{quote(case_id, safe='')}"
        events = get(path + "/visits")
        for event in events:
            EVENT_SCHEMA.validate(event)
            if event["case_id"] != case_id:
                raise ValueError("预览中的拜访商机编号不匹配")

        def read_analysis(event):
            try:
                data = get(f"{path}/analysis?seq={event['seq']}")
            except HTTPError as error:
                if error.code == 404 and json.load(error).get("error", {}).get("code") == "ANALYSIS_NOT_FOUND":
                    return None
                raise
            snapshot, report = data["snapshot"], data["report"]
            validate_risk_snapshot(snapshot, allow_gold=False)
            validate_prediction_strategy_report(report)
            return snapshot, report

        added = store_case(connection, case_id, entry["display_name"], entry["customer"], events, read_analysis)
        counts[case_id] = {"visits": len(events), "new_analyses": added}
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-a-dir", type=Path, default=ROOT / "agent A")
    parser.add_argument("--init-db", action="store_true", help="导入前依次执行建表脚本")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--copy-preview-from")
    args = parser.parse_args()
    if not (args.agent_a_dir / "src" / "service.py").is_file():
        parser.error("找不到 Agent A 源码，请检查 --agent-a-dir")
    with psycopg.connect(
        host="127.0.0.1", port=args.port, dbname="sales_agent_dev", user="postgres",
        password=getpass("PostgreSQL postgres 用户密码："), connect_timeout=5,
    ) as connection:
        database_dir = ROOT / "database"
        scripts = sorted(database_dir.glob("00*.sql")) if args.init_db else [database_dir / "005_opportunities.sql"]
        for script in scripts:
            connection.execute(script.read_text(encoding="utf-8"))
        counts = import_built_in(connection, args.agent_a_dir.resolve())
        if args.copy_preview_from:
            counts.update(copy_preview_cases(connection, args.copy_preview_from))
    print(json.dumps(counts, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
