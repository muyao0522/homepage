"""用一条学生测试事件验证风险接口、结局与策略以及 PostgreSQL 入库。"""

import argparse
import json
import os
import sys
from getpass import getpass
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from jsonschema import ValidationError

from analysis_storage import load_latest_analysis, save_analysis
from generate_student_event_import import ROOT, load_events


def fetch_agent_a_snapshot(base_url, case_id, seq):
    query = urlencode({"seq": seq})
    url = f"{base_url.rstrip('/')}/api/cases/{quote(case_id, safe='')}/snapshots?{query}"
    try:
        with urlopen(url, timeout=15) as response:
            snapshot = json.load(response)
    except HTTPError as error:
        raise ValueError(f"Agent A 查询 {case_id}/{seq} 失败（HTTP {error.code}）") from error
    except (URLError, TimeoutError) as error:
        raise ValueError(f"无法连接 Agent A，请确认服务已启动：{base_url}") from error
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Agent A 返回的快照不是有效的 JSON") from error
    if not isinstance(snapshot, dict) or (snapshot.get("case_id"), snapshot.get("seq")) != (case_id, seq):
        raise ValueError(f"Agent A 返回的快照与请求事件 {case_id}/{seq} 不匹配")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="只生成分析结果，不连接数据库")
    modes.add_argument("--read", action="store_true", help="只回查 case_06 的首条跟进")
    parser.add_argument("--agent-a-url", help="从该 Agent A 服务获取风险快照")
    args = parser.parse_args()
    if args.read and args.agent_a_url:
        parser.error("--read 只查询数据库，不能与 --agent-a-url 同时使用")

    if args.read:
        with connect_local_database() as connection:
            analysis = load_latest_analysis(connection, "case_06", 1)
        if analysis is None:
            raise SystemExit("没有查到 case_06 第 1 条跟进的完整分析")
        report = analysis["report"]
        print(json.dumps({
            "case_id": report["case_id"],
            "seq": report["seq"],
            "pred_outcome": report["outcome"]["pred_outcome"],
            "prob_win": report["outcome"]["prob_win"],
            "strategy_count": len(report["strategies"]),
            **{key: analysis[key] for key in ("snapshot_id", "prediction_id", "strategy_id")},
        }, ensure_ascii=False))
        return

    # Agent B 固定使用规则和模板，先验证风险接口与数据库流程。
    os.environ["OUTCOME_MODE"] = "rule"
    os.environ["STRATEGY_USE_LLM"] = "0"
    sys.path.insert(0, str(ROOT))
    from agent_b.outcome_agent import validate_risk_snapshot
    from run_pipeline import predict_risk
    from agent_b.strategy_agent import generate_prediction_strategy_report

    event = next(
        item for item in load_events()
        if item["case_id"] == "case_06" and item["seq"] == 1
    )
    if args.agent_a_url:
        try:
            snapshot = fetch_agent_a_snapshot(args.agent_a_url, event["case_id"], event["seq"])
            validate_risk_snapshot(snapshot, allow_gold=False)
        except ValueError as error:
            parser.exit(1, f"{error}\n")
        except ValidationError as error:
            parser.exit(1, f"Agent A 快照未通过风险 Schema 校验：{error.json_path}\n")
    else:
        snapshot = predict_risk(event)
    report = generate_prediction_strategy_report(snapshot)
    result = {
        "case_id": event["case_id"],
        "seq": event["seq"],
        "pred_outcome": report["outcome"]["pred_outcome"],
        "prob_win": report["outcome"]["prob_win"],
        "strategy_count": len(report["strategies"]),
        "risk_source": "agent_a_http" if args.agent_a_url else "student_baseline",
    }
    if not args.dry_run:
        with connect_local_database() as connection:
            result.update(save_analysis(connection, event, snapshot, report))
    print(json.dumps(result, ensure_ascii=False))


def connect_local_database():
    import psycopg

    return psycopg.connect(
        host="localhost", port=5432, dbname="sales_agent_dev", user="postgres",
        password=getpass("PostgreSQL postgres 用户密码："), connect_timeout=5,
    )


if __name__ == "__main__":
    main()
