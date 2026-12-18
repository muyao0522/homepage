#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_all_cases.py
=================
遍历训练集里的全部 case_*，为每个 case 跑一遍完整链路：

    features.jsonl -> risk_agent.py -> agent 文本输出
                   -> risk_to_schema.py -> risk_predictions.jsonl

并对转换出的 JSONL 做结构与一致性校验，最后输出汇总表和 summary.json。

两种运行方式
------------
1. 真实调用 API（默认）：
   python test_all_cases.py
   python test_all_cases.py --only case_01,case_05
   python test_all_cases.py --reuse          # 已有 agent 输出则跳过，只重新转换
   python test_all_cases.py --skip-agent     # 完全不调 API，只转换已有输出

2. 离线 mock（不调用 API，用于验证脚本与转换逻辑）：
   python test_all_cases.py --mock

产物
----
默认写到 <repo>/test_runs_agent/<case_id>/：
  agent_output.txt        risk_agent.py 的文本结果
  risk_predictions.jsonl  转换后的 schema JSONL
  agent.log / convert.log 两个阶段的标准输出与错误
summary.json              全部 case 的结果汇总

退出码
------
0 全部 case 通过；1 有失败；2 参数/输入错误。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONVERT_SCRIPT = ROOT / "risk_to_schema.py"
DATA_ROOT = ROOT.parents[2] / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2"
DEFAULT_DATASET = DATA_ROOT / "01_训练集"

CATEGORY_KEYS = {
    "预算": "budget",
    "决策链": "decision_chain",
    "竞争": "competition",
    "时间进度": "timeline",
    "客户关系": "relationship",
}
STATUS_ENUM = {"present", "uncertain", "absent"}
LEVEL_ENUM = {"low", "medium", "high", "critical"}

# mock 模式下使用的合法状态转移：无 -> 出现 -> 存续 -> 转变 -> 消除 -> 无
MOCK_NEXT_STATE = {
    "无": "出现",
    "出现": "存续",
    "存续": "转变",
    "转变": "消除",
    "消除": "无",
}

SEQ_RE = re.compile(r"当前 seq：(\d+)")
PREV_STATE_RE = re.compile(r"上一个 seq 的.+?状态：(\S+)")


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# 运行 risk_agent.py
# ---------------------------------------------------------------------------

QUOTE_CANDIDATES = (
    r'"evidence": "((?:[^"\\]|\\.)*)"',
    r'"new_facts": \["((?:[^"\\]|\\.)*)"',
)


def _mock_quote(user: str) -> str | None:
    """从当前 seq 的 JSON 行里取一段原文，保证引文逐字可核验。"""
    marker = "以下每行是一个 seq 的 JSON 快照，从第 1 个 seq 到当前 seq："
    history = user.split(marker, 1)[1].split("\n\n", 1)[0] if marker in user else user
    current_line = history.strip().splitlines()[-1] if history.strip() else ""
    for pattern in QUOTE_CANDIDATES:
        match = re.search(pattern, current_line)
        if match:
            try:
                return json.loads('"' + match.group(1) + '"')
            except json.JSONDecodeError:
                continue
    return None


def _mock_call_model(messages, api_key, base_url, model, label=""):
    """离线 mock：按合法转移生成单个风险区块，不访问网络。"""
    user = messages[1]["content"]
    seq_match = SEQ_RE.search(user)
    prev_match = PREV_STATE_RE.search(user)
    seq = seq_match.group(1) if seq_match else "?"
    previous = prev_match.group(1) if prev_match else "无"
    state = MOCK_NEXT_STATE.get(previous, "出现")

    if state in ("出现", "存续", "转变"):
        quote = _mock_quote(user)
        if quote:
            certainty = "uncertain" if state == "转变" else "present"
            basis = f"seq {seq}「{quote}」"
        else:
            state = "消除" if previous in ("出现", "存续", "转变") else "无"
            certainty = "absent"
            basis = "无"
    else:
        certainty = "absent"
        basis = "无"

    content = (
        f"类型：{label}\n"
        f"状态：{state}\n"
        f"确定性：{certainty}\n"
        "等级：medium\n"
        f"依据：{basis}\n"
        "缺口：无"
    )
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0},
    }


def run_agent_case(case_dir: Path, output_path: Path, log_path: Path, mock: bool) -> int:
    """用 risk_agent 库逐 seq、逐类运行；输出与转换器兼容的文本。"""
    try:
        from src.risk_core import risk_agent as ra
    except ModuleNotFoundError:
        import risk_agent as ra

    features = case_dir / "features.jsonl"
    try:
        rows = ra.read_rows(features)
    except Exception as exc:  # noqa: BLE001
        log_path.write_text(f"读取 features 失败：{exc}\n", encoding="utf-8")
        return 2

    key = base = model = ""
    if not mock:
        ra.load_env()
        key = (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
        if not key:
            log_path.write_text("缺少 DEEPSEEK_API_KEY\n", encoding="utf-8")
            return 2
        base = (os.environ.get("DEEPSEEK_BASE_URL") or "").strip() or ra.DEFAULT_BASE_URL
        model = (os.environ.get("DEEPSEEK_MODEL") or "").strip() or ra.DEFAULT_MODEL

    histories = {category: [] for category in ra.CATEGORIES}
    previous = {category: "无" for category in ra.CATEGORIES}
    blocks: dict[int, dict[str, str]] = {}

    try:
        for index, row in enumerate(rows):
            seq = int(row["seq"])
            blocks[seq] = {}
            for category in ra.CATEGORIES:
                messages = ra.build_messages(
                    rows, histories[category], index, category, previous[category]
                )
                if mock:
                    response = _mock_call_model(messages, "", "", "", category)
                else:
                    response = ra.call_model(messages, key, base, model, label=category)
                content, _usage = ra.extract_content(response)
                content = ra.clean_content(content)
                ra.check_content(content, seq, category, previous[category], rows, index)
                blocks[seq][category] = content

                fields = ra.parse_fields(content)
                if fields.get("状态") in ra.RISK_STATES:
                    previous[category] = fields["状态"]
                histories[category].append(
                    f"【seq {seq} 的{category}风险输出】\n{content}"
                )
    except Exception as exc:  # noqa: BLE001
        log_path.write_text(f"运行失败：{type(exc).__name__}: {exc}\n", encoding="utf-8")
        return 1

    lines = [
        f"商机风险诊断：{rows[0].get('case_id')}",
        f"数据文件：{features}",
        f"模型：{'mock' if mock else model}",
        "",
    ]
    for row in rows:
        seq = int(row["seq"])
        lines.append(
            f"===== seq {seq} | {row.get('date', '')} | {row.get('stage_after', '')} ====="
        )
        for category in ra.CATEGORIES:
            lines.append(blocks[seq][category])
            lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    log_path.write_text(
        f"{'mock' if mock else 'real'}：{len(rows)} seqs，{len(rows) * len(ra.CATEGORIES)} 次判定\n",
        encoding="utf-8",
    )
    return 0


# ---------------------------------------------------------------------------
# 运行 risk_to_schema.py
# ---------------------------------------------------------------------------

def run_converter(
    agent_file: Path,
    features_file: Path,
    output_path: Path,
    log_path: Path,
    strict: bool,
    state_map: str | None,
    timeout: int,
) -> int:
    command = [
        sys.executable,
        str(CONVERT_SCRIPT),
        str(agent_file),
        str(features_file),
        "-o",
        str(output_path),
        "--overwrite",
    ]
    if strict:
        command.append("--strict")
    if state_map:
        command.extend(["--state-map", state_map])

    with log_path.open("w", encoding="utf-8") as handle:
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                text=True,
            )
        except subprocess.TimeoutExpired:
            handle.write(f"\n[test] 超时：{timeout}s\n")
            return 124
    return result.returncode


# ---------------------------------------------------------------------------
# 校验转换结果
# ---------------------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} 第 {lineno} 行不是合法 JSON：{exc}") from exc
    return rows


def validate_case(case_id: str, features_path: Path, jsonl_path: Path) -> tuple[list[str], dict]:
    errors: list[str] = []
    features = read_jsonl(features_path)
    predictions = read_jsonl(jsonl_path)

    feature_seqs = [int(row["seq"]) for row in features]
    pred_seqs = [int(row.get("seq", -1)) for row in predictions]

    if len(predictions) != len(features):
        errors.append(f"记录数 {len(predictions)} != features 行数 {len(features)}")
    if pred_seqs != feature_seqs:
        errors.append(f"seq 序列不一致：{pred_seqs[:5]}... vs {feature_seqs[:5]}...")

    feature_by_seq = {int(row["seq"]): row for row in features}
    present_counts = {key: 0 for key in CATEGORY_KEYS.values()}
    uncertain_counts = {key: 0 for key in CATEGORY_KEYS.values()}

    for row in predictions:
        seq = int(row.get("seq", -1))
        if row.get("case_id") != case_id:
            errors.append(f"seq {seq}: case_id={row.get('case_id')!r} != {case_id!r}")
            break
        feature = feature_by_seq.get(seq)
        if feature is None:
            errors.append(f"seq {seq}: features 中不存在")
            continue
        if row.get("context", {}).get("stage") != feature.get("stage_after"):
            errors.append(f"seq {seq}: context.stage 与 features.stage_after 不一致")
        if not isinstance(row.get("context", {}).get("cadence"), dict):
            errors.append(f"seq {seq}: context.cadence 不是 object")

        risks = row.get("risks")
        if not isinstance(risks, dict) or set(risks) != set(CATEGORY_KEYS.values()):
            errors.append(f"seq {seq}: risks 键集合不正确")
            continue

        for key, risk in risks.items():
            if not isinstance(risk, dict):
                errors.append(f"seq {seq} {key}: 不是 object")
                continue
            if risk.get("status") not in STATUS_ENUM:
                errors.append(f"seq {seq} {key}: status={risk.get('status')!r}")
            if risk.get("level") not in LEVEL_ENUM:
                errors.append(f"seq {seq} {key}: level={risk.get('level')!r}")
            if not isinstance(risk.get("claim"), str):
                errors.append(f"seq {seq} {key}: claim 不是 string")
            if risk.get("status") == "present":
                present_counts[key] += 1
            elif risk.get("status") == "uncertain":
                uncertain_counts[key] += 1
            evidence = risk.get("evidence")
            if not isinstance(evidence, list):
                errors.append(f"seq {seq} {key}: evidence 不是 array")
            else:
                for item in evidence:
                    if not isinstance(item, dict):
                        errors.append(f"seq {seq} {key}: evidence 项不是 object")
                        continue
                    if not isinstance(item.get("seq"), int) or not isinstance(item.get("quote"), str):
                        errors.append(f"seq {seq} {key}: evidence 缺少 seq/quote")
                    elif item["seq"] > seq or item["seq"] < 1:
                        errors.append(f"seq {seq} {key}: evidence 引用了非法 seq {item['seq']}")
            gaps = risk.get("gaps")
            if not isinstance(gaps, list) or any(not isinstance(gap, str) for gap in gaps):
                errors.append(f"seq {seq} {key}: gaps 不是字符串数组")

        if len(errors) >= 20:
            errors.append("……错误过多，已截断")
            break

    stats = {
        "case_id": case_id,
        "seqs": len(features),
        "present": present_counts,
        "uncertain": uncertain_counts,
    }
    return errors, stats


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def discover_cases(dataset: Path, only: set[str]) -> list[Path]:
    cases = []
    for features in sorted(dataset.glob("case_*/features.jsonl")):
        case_dir = features.parent
        if only and case_dir.name not in only:
            continue
        cases.append(case_dir)
    return cases


def count_seqs(features_path: Path) -> int:
    return sum(
        1
        for line in features_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="遍历训练集所有 case_*，运行 agent、转换 JSONL 并校验。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python test_all_cases.py --mock                 # 离线跑通全流程\n"
            "  python test_all_cases.py                        # 真实调用 API\n"
            "  python test_all_cases.py --only case_01         # 只跑一个 case\n"
            "  python test_all_cases.py --reuse                # 复用已有 agent 输出\n"
            "  python test_all_cases.py --skip-agent           # 只转换，不调 API\n"
        ),
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help=f"数据集目录（默认 {DEFAULT_DATASET}）",
    )
    parser.add_argument(
        "--workdir",
        type=Path,
        default=ROOT.parents[2] / "test_runs_agent",
        help="产物目录（默认 <repo>/test_runs_agent）",
    )
    parser.add_argument(
        "--only",
        help="只跑指定 case，逗号分隔，例如 case_01,case_05",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="不调用 API，用内置 mock 模型验证 agent + 转换链路",
    )
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="workdir 里已有 agent_output.txt 时跳过 agent 阶段",
    )
    parser.add_argument(
        "--skip-agent",
        action="store_true",
        help="完全不运行 agent，只转换 workdir 里已有的 agent_output.txt",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="转换时缺少 seq/类别直接失败（传给 risk_to_schema.py）",
    )
    parser.add_argument(
        "--state-map",
        help="透传给 risk_to_schema.py 的状态映射",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=7200,
        help="单个 case 的 agent/转换超时秒数（默认 7200）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只列出将要处理的 case 和命令，不执行",
    )
    args = parser.parse_args()

    dataset = args.dataset if args.dataset.is_absolute() else ROOT / args.dataset
    if not dataset.is_dir():
        log(f"错误：数据集目录不存在：{dataset}")
        return 2

    only = {item.strip() for item in (args.only or "").split(",") if item.strip()}
    cases = discover_cases(dataset, only)
    if not cases:
        log(f"错误：在 {dataset} 下没有找到 case_*/features.jsonl")
        return 2

    total_seqs = sum(count_seqs(case / "features.jsonl") for case in cases)
    log(f"数据集：{dataset}")
    log(f"case 数：{len(cases)}；seq 总数：{total_seqs}")
    if args.mock:
        log("模式：mock（不调用 API）")
    elif args.skip_agent:
        log("模式：只转换已有 agent 输出（不调用 API）")
    else:
        log(f"模式：真实调用 API（预计约 {total_seqs * len(CATEGORY_KEYS)} 次请求）")

    if args.dry_run:
        for index, case_dir in enumerate(cases, 1):
            seqs = count_seqs(case_dir / "features.jsonl")
            out_dir = args.workdir / case_dir.name
            log(
                f"[{index}/{len(cases)}] {case_dir.name}：{seqs} seqs -> "
                f"{out_dir / 'agent_output.txt'}，{out_dir / 'risk_predictions.jsonl'}"
            )
        return 0

    if not CONVERT_SCRIPT.is_file():
        log(f"错误：缺少脚本 {CONVERT_SCRIPT}")
        return 2

    args.workdir.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    started_at = time.monotonic()

    for index, case_dir in enumerate(cases, 1):
        case_id = case_dir.name
        features_file = case_dir / "features.jsonl"
        seqs = count_seqs(features_file)
        out_dir = args.workdir / case_id
        out_dir.mkdir(parents=True, exist_ok=True)
        agent_file = out_dir / "agent_output.txt"
        json_file = out_dir / "risk_predictions.jsonl"
        agent_log = out_dir / "agent.log"
        convert_log = out_dir / "convert.log"

        log(f"[{index}/{len(cases)}] {case_id}：{seqs} seqs")
        started = time.monotonic()
        errors: list[str] = []

        # 1. agent 输出
        reuse_agent = (args.reuse or args.skip_agent) and agent_file.is_file() and agent_file.stat().st_size > 0
        if reuse_agent:
            log("    agent：复用已有输出")
            agent_rc = 0
        elif args.skip_agent:
            errors.append(f"缺少 agent 输出：{agent_file}")
            agent_rc = 1
        else:
            label = "mock agent" if args.mock else "agent（真实 API）"
            log(f"    agent：运行 {label} ...")
            agent_rc = run_agent_case(case_dir, agent_file, agent_log, args.mock)
            if agent_rc != 0:
                errors.append(f"agent 退出码 {agent_rc}（日志 {agent_log}）")

        # 2. 转换为 schema JSONL
        if agent_rc == 0:
            log("    转换：运行 risk_to_schema.py ...")
            convert_rc = run_converter(
                agent_file,
                features_file,
                json_file,
                convert_log,
                args.strict,
                args.state_map,
                args.timeout,
            )
            if convert_rc != 0:
                errors.append(f"转换退出码 {convert_rc}（日志 {convert_log}）")

        # 3. 校验
        stats = {"case_id": case_id, "seqs": seqs, "present": {}, "uncertain": {}}
        if not errors:
            try:
                validate_errors, stats = validate_case(case_id, features_file, json_file)
                errors.extend(validate_errors)
            except ValueError as exc:
                errors.append(str(exc))

        elapsed = time.monotonic() - started
        status = "PASS" if not errors else "FAIL"
        if errors:
            for message in errors[:5]:
                log(f"    ✗ {message}")
            if len(errors) > 5:
                log(f"    ……另有 {len(errors) - 5} 条错误")

        present = stats.get("present", {})
        uncertain = stats.get("uncertain", {})
        present_text = " ".join(f"{key}={present.get(key, 0)}" for key in CATEGORY_KEYS.values())
        uncertain_text = " ".join(
            f"{key}={uncertain.get(key, 0)}" for key in CATEGORY_KEYS.values()
        )
        log(f"    {status}（{elapsed:.1f}s）present: {present_text}")
        log(f"    uncertain: {uncertain_text}")

        results.append(
            {
                "case_id": case_id,
                "status": status,
                "seqs": seqs,
                "present": present,
                "uncertain": uncertain,
                "errors": errors,
                "agent_output": str(agent_file),
                "risk_predictions": str(json_file),
                "elapsed_seconds": round(elapsed, 2),
            }
        )

    elapsed_total = time.monotonic() - started_at
    summary_path = args.workdir / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "dataset": str(dataset),
                "mock": args.mock,
                "cases": results,
                "passed": sum(1 for item in results if item["status"] == "PASS"),
                "failed": sum(1 for item in results if item["status"] == "FAIL"),
                "elapsed_seconds": round(elapsed_total, 2),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n===== 汇总 =====")
    print(f"{'case':<12}{'seqs':>6}{'结果':>8}  输出")
    for item in results:
        print(
            f"{item['case_id']:<12}{item['seqs']:>6}{item['status']:>8}  "
            f"{item['risk_predictions']}"
        )
    passed = sum(1 for item in results if item["status"] == "PASS")
    print(f"\n通过：{passed}/{len(results)}；总耗时 {elapsed_total:.1f}s")
    print(f"汇总文件：{summary_path.resolve()}")

    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
