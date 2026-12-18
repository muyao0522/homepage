#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
risk_to_schema.py
=================
把 risk_agent.py 输出的文本结果转换成符合 risk.schema.json 的 JSONL
（每个 case_id + seq 一条记录，可直接作为 risk_predictions.jsonl 使用）。

输入
----
1. agent 输出文件（risk_agent.py 生成的 .txt）
   - 新格式：按风险类别分节，每个区块六个字段（类型/状态/确定性/等级/依据/缺口）
   - 兼容旧格式：每个区块六字段（含“风险状态”）、以及按 seq 排列的旧文件
2. 原始 case 文件：case 目录或 features.jsonl
   用于补全 case_id、seq 列表、context.stage、context.cadence，并校验覆盖情况

输出
----
JSONL，一行一个 {case_id, seq, context, risks} 对象，五类风险齐全：
budget / decision_chain / competition / timeline / relationship

转换规则
--------
- 优先使用 agent 输出的“确定性”（present/uncertain/absent）作为 schema status；
  这样恢复的 uncertain 会原样进入 JSONL。
- 没有“确定性”时，才把生命周期状态（出现/存续/转变/消除/无）按 --state-map 映射：
    出现/存续/转变 -> present；消除/无 -> absent
- 旧格式如果已有英文状态（present/uncertain/absent），直接沿用。
- claim 使用 agent 的“依据”文本；evidence 从中解析 seq N「原文」；
  引文必须能在 features 原文中逐字找到，找不到的会被丢弃并计入统计；
  加 --strict-evidence 时改为直接失败。
- gaps 把“缺口”按 / 拆成数组，“无”转为空数组；
- context.stage 取 features.stage_after，cadence 取 features.cadence；
- 缺少的 seq / 风险类别默认按 absent 补齐并告警（--strict 则直接失败）；
- agent 输出中多出、features 里不存在的 seq 会被忽略并告警。

用法
----
python risk_to_schema.py case_05_risk_merged.txt <数据根>/01_训练集/case_05
python risk_to_schema.py out.txt features.jsonl -o risk_predictions.jsonl
python risk_to_schema.py out.txt features.jsonl --overwrite
python risk_to_schema.py out.txt features.jsonl --strict
python risk_to_schema.py out.txt features.jsonl \
    --state-map "出现=present,存续=present,转变=uncertain,消除=absent,无=absent"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# agent 的五类风险 -> schema 的 risks 键
CATEGORY_KEYS = {
    "预算": "budget",
    "决策链": "decision_chain",
    "竞争": "competition",
    "时间进度": "timeline",
    "客户关系": "relationship",
}

STATUS_ENUM = ("present", "uncertain", "absent")
LEVEL_ENUM = ("low", "medium", "high", "critical")
MERGED_STATES = ("出现", "存续", "转变", "消除", "无")

# 合并状态 -> schema status 的默认映射
DEFAULT_STATE_MAP = {
    "出现": "present",
    "存续": "present",
    "转变": "present",
    "消除": "absent",
    "无": "absent",
}

FIELD_LABELS = ("类型：", "状态：", "确定性：", "风险状态：", "等级：", "依据：", "缺口：")

# 生命周期状态与确定性的合法组合（与 risk_agent.py 保持一致）
STATE_CERTAINTY = {
    "出现": {"present", "uncertain"},
    "存续": {"present", "uncertain"},
    "转变": {"present", "uncertain"},
    "无": {"absent", "uncertain"},
    "消除": {"absent"},
}

CASE_RE = re.compile(r"^商机风险诊断：\s*(.+?)\s*$")
FEATURES_RE = re.compile(r"^数据文件：\s*(.+?)\s*$")
CATEGORY_RE = re.compile(r"^【风险类别\s*\d+\s*/\s*\d+\s*：\s*([^】]+?)\s*】")
SEQ_RE = re.compile(r"^=====\s*seq\s+(\d+)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*=====\s*$")
QUOTED_EVIDENCE_RE = re.compile(r"seq\s*(\d+)\s*「(.*?)」")


def warn(message: str) -> None:
    print(f"[警告] {message}", file=sys.stderr)


def fail(message: str) -> None:
    print(f"错误：{message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# 解析 agent 输出
# ---------------------------------------------------------------------------

def parse_fields(lines: list[str]) -> dict[str, str]:
    """把一个区块的若干行解析成 {字段名: 值}，支持字段续行。"""
    fields: dict[str, str] = {}
    current: str | None = None

    for raw in lines:
        line = raw.rstrip()
        matched = None
        for label in FIELD_LABELS:
            if line.startswith(label):
                name = label[:-1]
                fields[name] = line[len(label):].strip()
                current = name
                matched = label
                break
        if matched:
            continue
        # 模型偶尔把长依据换行，这里并回上一个字段
        if current and line.strip():
            fields[current] = (fields[current] + " " + line.strip()).strip()

    return fields


def parse_agent_output(path: Path) -> tuple[dict, dict[int, dict], dict[tuple[int, str], dict]]:
    """解析 agent 文本结果。

    返回 (header, meta, blocks)：
      header: {"case_id": ..., "features": ...}
      meta:   {seq: {"date": ..., "stage": ...}}
      blocks: {(seq, 中文类别): {字段名: 值}}
    """
    text = path.read_text(encoding="utf-8-sig")
    header = {"case_id": None, "features": None}
    meta: dict[int, dict] = {}
    blocks: dict[tuple[int, str], dict] = {}

    section: str | None = None
    seq: int | None = None
    block_lines: list[str] = []

    def flush() -> None:
        nonlocal block_lines
        if seq is None or not block_lines:
            block_lines = []
            return

        # 一个 seq 区块里可能有一个（新格式）或多个（旧格式）风险子区块，
        # 每个子区块都以“类型：”开头。
        subs: list[list[str]] = []
        for line in block_lines:
            if line.lstrip().startswith("类型："):
                subs.append([line])
            elif subs:
                subs[-1].append(line)

        for sub in subs:
            fields = parse_fields(sub)
            category = (fields.get("类型") or section or "").strip()
            if not category:
                warn(f"seq {seq}: 区块缺少“类型：”，且不在风险类别分节内，已跳过")
                continue
            if category not in CATEGORY_KEYS:
                warn(f"seq {seq}: 未知风险类别 {category!r}，已跳过")
                continue
            key = (seq, category)
            if key in blocks:
                warn(f"seq {seq}「{category}」: 区块重复，使用后一个")
            blocks[key] = fields

        block_lines = []

    for raw in text.splitlines():
        line = raw.rstrip()

        match = CASE_RE.match(line)
        if match:
            header["case_id"] = match.group(1).strip()
            continue

        match = FEATURES_RE.match(line)
        if match:
            header["features"] = match.group(1).strip()
            continue

        match = CATEGORY_RE.match(line)
        if match:
            flush()
            seq = None
            section = match.group(1).strip()
            continue

        match = SEQ_RE.match(line)
        if match:
            flush()
            seq = int(match.group(1))
            meta[seq] = {"date": match.group(2).strip(), "stage": match.group(3).strip()}
            continue

        if seq is not None:
            block_lines.append(line)

    flush()
    return header, meta, blocks


# ---------------------------------------------------------------------------
# 读取 features
# ---------------------------------------------------------------------------

def load_features(path: Path) -> tuple[Path, list[dict]]:
    if path.is_dir():
        path = path / "features.jsonl"
    if not path.is_file():
        raise ValueError(f"找不到 features 文件：{path}")

    rows: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} 第 {lineno} 行不是合法 JSON：{exc}") from exc
        if not isinstance(row, dict) or "case_id" not in row or "seq" not in row:
            raise ValueError(f"{path} 第 {lineno} 行缺少 case_id 或 seq")
        try:
            int(row["seq"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path} 第 {lineno} 行 seq 不是整数") from exc
        rows.append(row)

    if not rows:
        raise ValueError(f"{path} 没有有效数据")

    rows.sort(key=lambda item: int(item["seq"]))
    case_ids = {str(item["case_id"]) for item in rows}
    if len(case_ids) != 1:
        raise ValueError(f"{path} 包含多个 case_id：{sorted(case_ids)}")

    seqs = [int(item["seq"]) for item in rows]
    if len(seqs) != len(set(seqs)):
        raise ValueError(f"{path} 存在重复 seq")

    return path, rows


# ---------------------------------------------------------------------------
# 字段转换
# ---------------------------------------------------------------------------

def resolve_status(
    fields: dict[str, str],
    state_map: dict[str, str],
    seq: int,
    category: str,
    strict: bool,
) -> str:
    """决定 schema 的 status。

    优先级：
    1. 新格式的“确定性”（present/uncertain/absent）——恢复的 uncertain 走这里；
    2. 旧格式的英文“状态”；
    3. 合并生命周期状态 -> state_map 的默认映射。
    """
    certainty = (fields.get("确定性") or "").strip()
    if certainty in STATUS_ENUM:
        state = (fields.get("状态") or "").strip()
        allowed = STATE_CERTAINTY.get(state)
        if allowed is not None and certainty not in allowed:
            warn(
                f"seq {seq}「{category}」: 状态 {state!r} 与确定性 {certainty!r} "
                f"组合不合法（允许：{'/'.join(sorted(allowed))}）"
            )
        return certainty

    legacy_state = (fields.get("状态") or "").strip()
    legacy_format = "风险状态" in fields

    if legacy_state in STATUS_ENUM:
        return legacy_state

    merged = legacy_state
    if merged in state_map:
        return state_map[merged]

    # 旧格式的“风险状态”兜底（例如“完成”不在默认映射里）
    if legacy_format:
        alt = (fields.get("风险状态") or "").strip()
        if alt in state_map:
            warn(f"seq {seq}「{category}」: 状态 {merged!r} 无法识别，改用风险状态 {alt!r}")
            return state_map[alt]

    message = f"seq {seq}「{category}」: 无法识别的状态 {merged!r}"
    if strict:
        raise ValueError(message + "（--strict 模式）")
    warn(message + "，按 absent 处理")
    return "absent"


def extract_evidence(
    text: str,
    seq: int,
    category: str,
    allow_fallback: bool = False,
) -> list[dict]:
    """从“依据”文本中解析 [{seq, quote}]。"""
    text = text.strip()
    if not text or text == "无":
        return []

    items: list[dict] = []
    seen: set[tuple[int, str]] = set()

    for match in QUOTED_EVIDENCE_RE.finditer(text):
        ev_seq = int(match.group(1))
        quote = match.group(2).strip()
        if not quote:
            continue
        key = (ev_seq, quote)
        if key in seen:
            continue
        seen.add(key)
        items.append({"seq": ev_seq, "quote": quote})

    # 没有引号时兜底：按分号切开，取每段第一个 “seq N” 之后的文字。
    # 只对存在的风险启用，避免把“无风险”的叙述性依据伪装成证据。
    if not items and allow_fallback:
        for segment in re.split(r"[；;]", text):
            match = re.search(r"seq\s*(\d+)", segment)
            if not match:
                continue
            quote = (
                segment[match.end():]
                .strip()
                .lstrip("：:，,、 「“\"'")
                .rstrip("」”\"'。 ")
            )
            if not quote:
                continue
            ev_seq = int(match.group(1))
            key = (ev_seq, quote)
            if key in seen:
                continue
            seen.add(key)
            items.append({"seq": ev_seq, "quote": quote})

    for item in items:
        if item["seq"] > seq:
            warn(f"seq {seq}「{category}」: 依据引用了未来的 seq {item['seq']}")

    return items


def collect_strings(value, out: list[str]) -> None:
    """递归收集 JSON 里的所有字符串值，用于逐字校验 evidence。"""
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            out.append(str(key))
            collect_strings(item, out)
    elif isinstance(value, list):
        for item in value:
            collect_strings(item, out)


def extract_gaps(text: str) -> list[str]:
    text = text.strip()
    if not text or text == "无":
        return []
    parts = re.split(r"\s*[/／]\s*", text)
    return [part for part in (item.strip() for item in parts) if part and part != "无"]


def default_risk() -> dict:
    return {
        "status": "absent",
        "level": "low",
        "claim": "无",
        "evidence": [],
        "gaps": [],
    }


def build_risk(
    fields: dict[str, str],
    state_map: dict[str, str],
    seq: int,
    category: str,
    strict: bool,
    feature_text: str = "",
    stats: dict | None = None,
    strict_evidence: bool = False,
) -> dict:
    status = resolve_status(fields, state_map, seq, category, strict)

    level = (fields.get("等级") or "").strip().lower()
    if level not in LEVEL_ENUM:
        message = f"seq {seq}「{category}」: 等级 {level!r} 不合法"
        if strict:
            raise ValueError(message + "（--strict 模式）")
        warn(message + "，按 low 处理")
        level = "low"

    basis = (fields.get("依据") or "").strip()
    if status != "absent" and not basis:
        warn(f"seq {seq}「{category}」: 状态为 {status}，但“依据”为空")

    evidence = extract_evidence(basis, seq, category, allow_fallback=False)
    if stats is not None:
        stats["evidence_total"] += len(evidence)

    # 后处理校验：引文必须能在 features 原文中逐字找到，找不到就丢弃
    if feature_text:
        kept = []
        for item in evidence:
            if item["quote"] in feature_text:
                kept.append(item)
            else:
                if strict_evidence:
                    raise ValueError(
                        f"seq {seq}「{category}」: 引文无法在 features 中找到："
                        f"{item['quote'][:60]!r}（--strict-evidence 模式）"
                    )
                if stats is not None:
                    stats["evidence_dropped"] += 1
                    if len(stats["dropped_examples"]) < 5:
                        stats["dropped_examples"].append(
                            (seq, category, item["quote"][:60])
                        )
        evidence = kept

    if status == "present" and not evidence and stats is not None:
        stats["present_without_evidence"] += 1

    return {
        "status": status,
        "level": level,
        "claim": basis,
        "evidence": evidence,
        "gaps": extract_gaps(fields.get("缺口") or ""),
    }


# ---------------------------------------------------------------------------
# 组装 schema 记录
# ---------------------------------------------------------------------------

def convert(
    features_rows: list[dict],
    blocks: dict[tuple[int, str], dict],
    header: dict,
    meta: dict[int, dict],
    state_map: dict[str, str],
    strict: bool,
    stats: dict,
    strict_evidence: bool,
) -> list[dict]:
    case_id = str(features_rows[0]["case_id"])
    feature_seqs = {int(row["seq"]) for row in features_rows}

    # 每个 seq 对应的 features 前缀字符串值，用于逐字校验 evidence
    feature_texts: dict[int, str] = {}
    buffer: list[str] = []
    for row in features_rows:
        collect_strings(row, buffer)
        feature_texts[int(row["seq"])] = "\n".join(buffer)

    if header.get("case_id") and header["case_id"] != case_id:
        warn(f"agent 文件头 case_id={header['case_id']!r} 与 features case_id={case_id!r} 不一致")
    for seq in sorted({s for (s, _) in blocks if s not in feature_seqs}):
        warn(f"agent 输出包含 features 中不存在的 seq {seq}，已忽略")

    records: list[dict] = []
    for row in features_rows:
        seq = int(row["seq"])
        risks: dict[str, dict] = {}

        for category, key in CATEGORY_KEYS.items():
            fields = blocks.get((seq, category))
            if fields is None:
                message = f"缺少 seq {seq} 的「{category}」区块"
                if strict:
                    raise ValueError(message + "（--strict 模式）")
                warn(message + "，按 absent 补齐")
                risks[key] = default_risk()
                continue
            risks[key] = build_risk(
                fields,
                state_map,
                seq,
                category,
                strict,
                feature_text=feature_texts.get(seq, ""),
                stats=stats,
                strict_evidence=strict_evidence,
            )

        stage = row.get("stage_after")
        if stage is None or str(stage).strip() == "":
            stage = meta.get(seq, {}).get("stage", "")
        cadence = row.get("cadence")
        context = {
            "stage": str(stage),
            "cadence": cadence if isinstance(cadence, dict) else {},
        }

        records.append(
            {
                "case_id": case_id,
                "seq": seq,
                "context": context,
                "risks": risks,
            }
        )

    try:
        from src.risk_core.format import normalize_snapshots
    except ImportError:  # 直接在本目录运行脚本时
        from format import normalize_snapshots

    return normalize_snapshots(records, features_rows)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_state_map(raw: str | None) -> dict[str, str]:
    mapping = dict(DEFAULT_STATE_MAP)
    if not raw:
        return mapping

    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise ValueError(f"--state-map 项格式应为 状态=status：{item!r}")
        state, status = (part.strip() for part in item.split("=", 1))
        if state not in MERGED_STATES:
            raise ValueError(f"--state-map 含未知状态 {state!r}；允许：{'/'.join(MERGED_STATES)}")
        if status not in STATUS_ENUM:
            raise ValueError(f"--state-map 含未知 status {status!r}；允许：{'/'.join(STATUS_ENUM)}")
        mapping[state] = status

    return mapping


def main() -> int:
    parser = argparse.ArgumentParser(
        description="把 risk_agent.py 的文本输出转换成 risk.schema.json 对应的 JSONL。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python risk_to_schema.py case_05_risk_merged.txt <数据根>/01_训练集/case_05\n"
            "  python risk_to_schema.py out.txt features.jsonl -o risk_predictions.jsonl\n"
            "  python risk_to_schema.py out.txt features.jsonl --strict\n"
        ),
    )
    parser.add_argument("agent_output", type=Path, help="risk_agent.py 生成的文本结果")
    parser.add_argument(
        "features",
        nargs="?",
        type=Path,
        help="case 目录或 features.jsonl；省略时读取 agent 文件头里的“数据文件”",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="输出 JSONL 路径；省略时默认 <case_id>_risk_predictions.jsonl",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="允许覆盖已存在的输出文件",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="遇到缺失 seq/类别、非法状态或等级时直接失败，而不是告警并补默认值",
    )
    parser.add_argument(
        "--state-map",
        help=(
            "覆盖合并状态到 schema status 的映射，例如 "
            '"出现=present,存续=present,转变=uncertain,消除=absent,无=absent"'
        ),
    )
    parser.add_argument(
        "--strict-evidence",
        action="store_true",
        help="引文无法在 features 原文中逐字找到时直接失败，而不是丢弃并告警",
    )
    args = parser.parse_args()

    if not args.agent_output.is_file():
        fail(f"agent 输出文件不存在：{args.agent_output}")
        return 2

    try:
        state_map = parse_state_map(args.state_map)
    except ValueError as exc:
        fail(str(exc))
        return 2

    try:
        header, meta, blocks = parse_agent_output(args.agent_output)
    except OSError as exc:
        fail(f"读取 agent 输出失败：{exc}")
        return 2

    features_path = args.features
    if features_path is None:
        raw = (header.get("features") or "").strip()
        if not raw:
            fail("没有给 features 路径，agent 文件头里也没有“数据文件”")
            return 2
        features_path = Path(raw)
        if not features_path.is_absolute() and not features_path.exists():
            alt = args.agent_output.parent / features_path
            if alt.exists():
                features_path = alt

    try:
        features_path, rows = load_features(features_path)
    except ValueError as exc:
        fail(str(exc))
        return 2

    case_id = str(rows[0]["case_id"])
    stats = {
        "evidence_total": 0,
        "evidence_dropped": 0,
        "present_without_evidence": 0,
        "dropped_examples": [],
    }
    try:
        records = convert(
            rows,
            blocks,
            header,
            meta,
            state_map,
            args.strict,
            stats,
            args.strict_evidence,
        )
    except ValueError as exc:
        fail(str(exc))
        return 1

    output_path = args.output or (Path.cwd() / f"{case_id}_risk_predictions.jsonl")
    if output_path.exists() and not args.overwrite:
        fail(f"输出文件已存在：{output_path}；如要覆盖请加 --overwrite")
        return 2
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        fail(f"写入 {output_path} 失败：{exc}")
        return 2

    status_counts = {
        status: {
            key: sum(
                1
                for record in records
                if record["risks"][key]["status"] == status
            )
            for key in CATEGORY_KEYS.values()
        }
        for status in STATUS_ENUM
    }
    print(f"case：{case_id}", file=sys.stderr)
    print(f"agent 输出：{args.agent_output}", file=sys.stderr)
    print(f"features：{features_path}", file=sys.stderr)
    print(f"seq 数：{len(records)}（seq {rows[0]['seq']} → {rows[-1]['seq']}）", file=sys.stderr)
    for status in ("present", "uncertain", "absent"):
        print(
            f"{status} 数："
            + "，".join(
                f"{key}={status_counts[status][key]}" for key in CATEGORY_KEYS.values()
            ),
            file=sys.stderr,
        )
    print(
        f"evidence：共 {stats['evidence_total']} 条，"
        f"丢弃（非原文）{stats['evidence_dropped']} 条；"
        f"present 但无有效原文 {stats['present_without_evidence']} 条",
        file=sys.stderr,
    )
    for seq, category, quote in stats["dropped_examples"]:
        print(f"    [示例] seq {seq}「{category}」: {quote!r}", file=sys.stderr)
    print(f"已写入：{output_path.resolve()}（{len(records)} 行）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
