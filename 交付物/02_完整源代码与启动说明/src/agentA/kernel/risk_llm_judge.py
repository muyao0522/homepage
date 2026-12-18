#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM 语义判定：直接让模型判断「五类风险各自的起点（onset）」。

为什么是 onset 而不是逐帧状态：
- 金标是阶跃函数（只开不关），逐帧判 354 次既贵又不稳，且模型没有全局视野；
- 一次给全 case，让模型回答「最早哪一帧这类风险真正成立」，天然对齐金标形状；
- 关键词表的根本问题是"说法没列全就漏、列全了就晚"，语义判定可以在没有任何字面触发词时
  识别出「预算口径收紧、可能跨年审批」这类表达。

设计要点：
1. 输入：该 case 全部帧的 (seq, 日期, 阶段, 每个变化的 field + evidence, new_facts)。
2. 允许模型用 new_facts 帮助理解，但**引用必须来自 changes[].evidence**（项目 V4 约束）。
3. 输出严格 JSON：五类各给 onset_seq / confidence / reason / evidence_seq / quote。
4. 校验：onset 必须存在且 ≤ 最大 seq；quote 必须是该 seq 的 evidence 逐字子串；
   不合格自动重试一次并带上错误信息（self-repair）。
5. 缓存原始响应，重跑不重复花钱。

用法：
    python kernel/risk_llm_judge.py --env-file "C:\\path\\to\\.env" --dry-run   # 只打印请求
    python kernel/risk_llm_judge.py --env-file ... --model deepseek-chat        # 真跑并评测
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

AGENT_A = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
if str(AGENT_A) not in sys.path:
    sys.path.insert(0, str(AGENT_A))

from sale_paths import PKG as DATASET  # noqa: E402

TRAIN = DATASET / "01_训练集"
TEST = DATASET / "02_学生测试集"
OUT_DIR = HERE / "rules_eval"
CACHE_DIR = OUT_DIR / "llm_cache"

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
CAT_CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
          "timeline": "时间进度", "relationship": "客户关系"}

SYSTEM = """你是资深 B2B 销售/采购经理，负责商机风险诊断。

【任务】
下面给你一个商机从头到尾的全部拜访变化（逐帧）。请判断五类业务风险各自的**起点（onset）**：
即"从第几帧起，这类风险已经成立"，而不是"哪几帧提到了相关话题"。

【五类业务风险：定义与判据】
| 类型 | 先问什么 | 有风险的样子 | 不能算 |
|---|---|---|---|
| 预算 | 钱从哪出、谁批、批到哪一步 | 只有口头预算、无额度/上会/批复时间；跨年重新立项；预算冻结或被砍 | 把客户热情当成预算已批 |
| 决策链 | 能拍板的人见了吗；评审/采购/法务走到哪 | 只见执行岗；评审未排期；决策人回避；流程在推进中加了一道 | 把业务负责人支持当成决策已定 |
| 竞争 | 客户还在看别家吗 | 竞品已进入评估动作（试用/比选/POC/比价）；客户内部出现自研路线 | 提过竞品就算风险；没听说就当没竞争 |
| 时间进度 | 客户要的时间，条件来得及吗 | 范围变大；里程碑后移；会议连续取消；关键前置条件缺位 | 只看单条，不跟前面比 |
| 客户关系 | 关键人还在推吗 | 关键人调岗/换人；口头支持不落地；响应明显变慢 | 关系好就等于没风险 |

技术类问题（技术验证失败、OCR/ASR、系统集成、架构、数据安全合规）不属于五类，只能当背景。

【口径（按历史标注实测得出，优先级高于上面的通用描述，必须遵守）】
1. 时间进度：客户对交付内容给出**优先级 / 先后顺序**（如"设计检索第一、变更分析第二"）即视为风险成立。
2. 竞争：只有**正式的竞品方案对比、预判竞争风险**才算事实成立；「了解竞品介入情况」「了解选型关键因素」属待办，不算。
3. 预算：只有出现**明确不利事实**（跨年需重新立项、预算冻结 / 被砍、预算口径收紧）才算成立；「给出报价区间」「确认预算来源与审批层级」「沟通 ROI 口径」都不算。
4. 决策链：业务负责人表态支持、但没有拍板证据 → 成立。
5. 客户关系：客户态度、关键人角色发生变化 → 成立。

【三态语义（必须严格区分，这是一切判断的前提）】
- present（风险已发生）：客户侧已有**明确的事实**直接支持该类风险，能指到某一帧的一句原句。
- uncertain（不能判定）：我方**尚未掌握**相关信息；客户没有表态；该类的关键要素还没被谈到。
  **「我方还没问到/还不知道」不是风险已发生，只能算 uncertain，不得判 present。**
- absent（明确排除）：有记录表明该类当前不成立（如明确无竞品参与、关键人稳定推进）。

【⚠ 最容易犯的两个错，请对照检查】
错一：把"我们要去了解/确认"当成"风险已暴露"。
- 「了解预算规模与费用构成方向」「确认预算来源与审批层级」「了解竞品介入情况」——
  这些是**待办/议题**，说明"我方准备去查"，不说明"客户已经出了状况"→ 不构成 present。
- 「财务口头提示：跨年预算需重新立项」「预算被冻结」「竞品已进场做 POC」——
  这些是**已发生的事实** → 构成 present。

错二：把"支持"当成"安全"。
- 「他说他支持这个方向，但强调别搞成 IT 自嗨」——业务负责人表态支持、但没有拍板证据，
  这正是**决策链风险成立的典型形态**：支持 ≠ 已定。→ 这类 frame 应当判 present。

【判断流程】
1. 逐帧扫，先判断该帧是否暴露了"客户侧的事实变化"（排除待办/议题句）。
2. 对五类分别取**最早**一个能被该帧某条 evidence 直接支持成立的帧。
3. 若某类从头到尾只有"我方想去了解"而没有事实，或该要素从未被谈到 → onset_seq 填 null。

【其它约束】
1. 风险一旦成立通常不会自行消失；只有出现反证（书面批复、竞品出局、关键人恢复推进）才可能解除。
2. `new_facts` 是变化摘要，可用来帮助理解，但引用只填 `(seq, field)`，程序会回填原文。
3. 同类风险只报最早成立的那一帧。

【输出格式：只输出 JSON，不要任何解释或 Markdown】
{
  "onsets": {
    "budget":          {"onset_seq": 12, "confidence": "high", "reason": "一句话理由", "evidence": {"seq": 12, "field": "budget.approval"}},
    "decision_chain":  {"onset_seq": null, "confidence": "low", "reason": "…", "evidence": null},
    "competition":     {...},
    "timeline":        {...},
    "relationship":    {...}
  }
}
要求：
1. onset_seq 必须是下方出现过的帧号；不判就填 null。
2. `evidence` 只填**帧号 + 字段名**（如 {"seq": 12, "field": "budget.approval"}），由程序回填原文；
   不要自己抄写原句。字段名必须与下方清单里该帧的 [字段] 完全一致。
3. onset 必须由该帧的这条变化**直接支持**，不能靠推测或跨帧拼接。"""


# ---------------------------------------------------------------- 环境与调用

def load_env_file(path: Path) -> None:
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k.strip(), v)


def resolve_config(args) -> Tuple[str, str, str]:
    key = (os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
           or getattr(args, "api_key", None) or "").strip()
    base = (os.getenv("DEEPSEEK_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "https://api.deepseek.com").strip()
    model = (getattr(args, "model", None) or os.getenv("DEEPSEEK_MODEL") or os.getenv("MODEL_CHAT") or "deepseek-chat").strip()
    return key, base.rstrip("/"), model


def endpoint(base: str) -> str:
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def call(messages: List[dict], key: str, base: str, model: str, timeout: int = 180) -> Dict[str, Any]:
    payload = json.dumps({
        "model": model, "messages": messages, "temperature": 0,
        "max_tokens": 1200, "stream": False, "thinking": {"type": "disabled"},
    }, ensure_ascii=False).encode()
    req = urllib.request.Request(endpoint(base), data=payload, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8",
        "Authorization": f"Bearer {key}",
    })
    last = ""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(last)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(exc)
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(last)
    raise RuntimeError(last)


def content_of(resp: dict) -> str:
    try:
        return (resp["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError) as exc:
        raise RuntimeError(f"响应异常：{json.dumps(resp, ensure_ascii=False)[:400]}") from exc


# ---------------------------------------------------------------- 输入组装

def load_rows(case_dir: Path) -> List[dict]:
    return [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def digest(case: str, rows: List[dict]) -> str:
    """把 case 压成模型可读的逐帧清单。"""
    lines = [f"case_id={case}，共 {len(rows)} 帧。格式：seq 帧号 | 日期 | 阶段 | 变化"]
    for row in rows:
        parts = [f"seq{row['seq']} | {row.get('date','')} | {row.get('stage_after','')}"]
        for ch in row.get("changes", []):
            parts.append(f"  - [{ch.get('field')}] {ch.get('evidence','')}")
        nf = row.get("new_facts") or []
        if nf:
            parts.append("  - new_facts: " + "；".join(nf))
        lines.append("\n".join(parts))
    return "\n".join(lines)


def evidence_at(rows: List[dict], seq: int) -> List[str]:
    for row in rows:
        if int(row["seq"]) == seq:
            return [ch.get("evidence", "") for ch in row.get("changes", []) if ch.get("evidence")]
    return []


def field_evidence(rows: List[dict], seq: int, field: str) -> Optional[str]:
    """按 (seq, field) 回填原文——证据由程序取，不靠模型抄写。"""
    for row in rows:
        if int(row["seq"]) != seq:
            continue
        for ch in row.get("changes", []):
            if ch.get("field") == field and ch.get("evidence"):
                return ch["evidence"]
        hits = [ch.get("evidence") for ch in row.get("changes", [])
                if ch.get("evidence") and field.split(".")[0] in (ch.get("field") or "")]
        if hits:
            return hits[0]
    return None


def validate(payload: Dict[str, Any], rows: List[dict], case: str) -> List[str]:
    errs: List[str] = []
    valid_seqs = {int(r["seq"]) for r in rows}
    fields_by_seq = {int(r["seq"]): [ch.get("field") for ch in r.get("changes", [])] for r in rows}
    onsets = payload.get("onsets")
    if not isinstance(onsets, dict):
        return ["缺少 onsets 字段"]
    for cat in CATEGORIES:
        item = onsets.get(cat)
        if not isinstance(item, dict):
            errs.append(f"{cat}: 缺失或不是对象")
            continue
        on = item.get("onset_seq")
        if on is None:
            continue
        if not isinstance(on, int) or on not in valid_seqs:
            errs.append(f"{cat}: onset_seq={on!r} 不是出现过的帧号")
            continue
        ev = item.get("evidence")
        if not isinstance(ev, dict) or not isinstance(ev.get("field"), str):
            errs.append(f"{cat}: 缺少 evidence.field")
            continue
        if field_evidence(rows, ev.get("seq", on), ev["field"]) is None:
            errs.append(f"{cat}: 第 {ev.get('seq', on)} 帧找不到字段 {ev['field']}")
    return errs


def judge_case(case: str, rows: List[dict], cfg, dry_run: bool, sample: int = 0) -> Optional[Dict[str, Any]]:
    key, base, model = cfg
    msg = [{"role": "system", "content": SYSTEM},
           {"role": "user", "content": digest(case, rows) + "\n\n请按 JSON 输出五类风险的 onset。"}]
    if dry_run:
        print(f"\n===== {case}：第 1 次请求（{len(msg[1]['content'])} 字符）=====")
        print(msg[1]["content"][:1500] + ("\n…（后略）" if len(msg[1]["content"]) > 1500 else ""))
        return None

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest_hash = hashlib.sha256((case + msg[0]["content"] + msg[1]["content"] + model).encode()).hexdigest()[:16]
    cache = CACHE_DIR / f"{case}_{digest_hash}_s{sample}.json"
    if cache.is_file():
        payload = json.loads(cache.read_text(encoding="utf-8"))
        print(f"  [{case}#{sample}] 命中缓存")
        return backfill_quotes(payload, rows)

    resp = call(msg, key, base, model)
    text = content_of(resp)
    payload = parse_json(text)
    errs = validate(payload, rows, case)
    if errs:
        print(f"  [{case}#{sample}] 校验失败 {len(errs)} 项，带错误重试一次：{errs[:3]}")
        retry = msg + [{"role": "assistant", "content": text},
                       {"role": "user", "content": "上面的输出有以下问题：" + "；".join(errs)
                        + "。请修正并只输出完整 JSON。"}]
        payload = parse_json(content_of(call(retry, key, base, model)))
        errs = validate(payload, rows, case)
        if errs:
            print(f"  [{case}#{sample}] 重试仍不合格：{errs[:3]}")
    cache.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return backfill_quotes(payload, rows)


def aggregate(samples: List[Dict[str, Any]]) -> Tuple[Dict[str, Optional[int]], Dict[str, int]]:
    """多轮投票：某类过半票数一致才采纳，否则判为无法确定（None）。

    返回 ({类别: onset}, {类别: 一致票数})。
    """
    from collections import Counter
    n = len(samples)
    onsets: Dict[str, Optional[int]] = {}
    agree: Dict[str, int] = {}
    for cat in CATEGORIES:
        votes = []
        for smp in samples:
            item = (smp.get("onsets") or {}).get(cat) or {}
            votes.append(item.get("onset_seq"))
        cnt = Counter(votes)
        top_value, top_n = cnt.most_common(1)[0]
        onsets[cat] = top_value if top_n * 2 > n else None
        agree[cat] = top_n
    return onsets, agree


def backfill_quotes(payload: Dict[str, Any], rows: List[dict]) -> Dict[str, Any]:
    """由程序回填逐字原文，保证 V4（证据可回溯）而不依赖模型抄写。"""
    for cat, item in (payload.get("onsets") or {}).items():
        if not isinstance(item, dict) or item.get("onset_seq") is None:
            continue
        ev = item.get("evidence") or {}
        seq = ev.get("seq", item["onset_seq"])
        quote = field_evidence(rows, seq, ev.get("field", "")) if ev.get("field") else None
        item["quote"] = quote
        item["quote_verified"] = quote is not None
    return payload


def parse_json(text: str) -> Dict[str, Any]:
    t = text.strip()
    if t.startswith("```"):
        t = "\n".join(t.splitlines()[1:])
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        t = t[i:j + 1]
    try:
        return json.loads(t)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"模型输出不是合法 JSON：{text[:300]}") from exc


# ---------------------------------------------------------------- 评测

def prf(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def score(cases: Dict[str, List[dict]], onset_map: Dict[str, Dict[str, Optional[int]]], verbose: bool = True):
    """按 (case, 类别) 打分并返回 (stat, macro, timing, grid)。"""
    stat = {c: [0, 0, 0] for c in CATEGORIES}
    exact = early = late = miss = spurious = 0
    grid = []
    for case, rows in cases.items():
        gold = {int(json.loads(l)["seq"]): json.loads(l)["risks"]
                for l in (TRAIN / case / "risk_labels.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        onsets = onset_map[case]
        cells = []
        for cat in CATEGORIES:
            g_on = next((s for s in sorted(gold) if gold[s][cat]["status"] == "present"), None)
            p_on = onsets.get(cat)
            if g_on is not None:
                if p_on is None: miss += 1
                elif p_on == g_on: exact += 1
                elif p_on < g_on: early += 1
                else: late += 1
            elif p_on is not None:
                spurious += 1
            for row in rows:
                seq = int(row["seq"])
                gp = gold[seq][cat]["status"] == "present"
                pp = p_on is not None and seq >= p_on
                t = stat[cat]
                if gp and pp: t[0] += 1
                elif pp: t[1] += 1
                elif gp: t[2] += 1
            cells.append(p_on)
        grid.append((case, cells))
    macro = sum(prf(*stat[c])[2] for c in CATEGORIES) / len(CATEGORIES)
    return stat, macro, (exact, early, late, miss, spurious), grid


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file")
    ap.add_argument("--api-key")
    ap.add_argument("--model")
    ap.add_argument("--samples", type=int, default=1, help="每个 case 跑几轮投票（默认 1）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.env_file:
        load_env_file(Path(args.env_file))
    cfg = resolve_config(args)
    if not args.dry_run and not cfg[0]:
        print("错误：没有 API key。用 --env-file 指向 .env，或设 DEEPSEEK_API_KEY / OPENAI_API_KEY。")
        return 2

    if args.dry_run:
        rows = load_rows(TRAIN / "case_02")
        judge_case("case_02", rows, cfg, dry_run=True)
        print(f"\n单次请求字符数 {len(digest('case_02', rows))}；6 个 case 合计约 "
              f"{sum(len(digest(p.name, load_rows(p))) for p in TRAIN.iterdir() if p.is_dir())} 字符")
        return 0

    print(f"模型 {cfg[2]}；接口 {endpoint(cfg[1])}；每个 case 采样 {args.samples} 轮\n")
    cases = {p.name: load_rows(p) for p in sorted(TRAIN.iterdir()) if (p / "features.jsonl").is_file()}

    all_samples: Dict[str, List[Dict[str, Any]]] = {}
    for case, rows in cases.items():
        samples = []
        for s in range(args.samples):
            print(f"[{case}#{s}] 请求中（{len(rows)} 帧）…")
            samples.append(judge_case(case, rows, cfg, dry_run=False, sample=s))
        all_samples[case] = samples
        for s, payload in enumerate(samples):
            on = {c: (payload.get("onsets", {}).get(c) or {}).get("onset_seq") for c in CATEGORIES}
            print(f"  #{s} → " + ", ".join(f"{c}={on[c]}" for c in CATEGORIES))

    # 多轮投票
    onset_map: Dict[str, Dict[str, Optional[int]]] = {}
    agree_map: Dict[str, Dict[str, int]] = {}
    for case, samples in all_samples.items():
        onsets, agree = aggregate(samples)
        onset_map[case] = onsets
        agree_map[case] = agree
        print(f"  [{case}] 投票结果 → " + ", ".join(f"{c}={onsets[c]}({agree[c]}/{len(samples)})" for c in CATEGORIES))

    # 逐轮分数（看方差）
    if args.samples > 1:
        print("\n" + "=" * 90)
        print("逐轮分数（同一 prompt 重复调用的波动）")
        print("=" * 90)
        for s in range(args.samples):
            single = {case: {c: ((all_samples[case][s].get("onsets") or {}).get(c) or {}).get("onset_seq")
                             for c in CATEGORIES} for case in cases}
            _, m, tmg, _ = score(cases, single, verbose=False)
            print(f"  第 {s} 轮：macro F1={m:.3f}  当期{tmg[0]} 提前{tmg[1]} 延迟{tmg[2]} 漏检{tmg[3]} 误报{tmg[4]}")

    # 投票后分数
    stat, macro, timing, grid = score(cases, onset_map)
    print("\n" + "=" * 90)
    print(f"投票后（{args.samples} 轮多数决）")
    print("=" * 90)
    header = "  " + f"{'case':10s}" + "".join(f"{c[:10]:<12s}" for c in CATEGORIES)
    print(header)
    for case, cells in grid:
        print(f"  {case:10s}" + "".join(f"{str(v):<12s}" for v in cells))

    for cat in CATEGORIES:
        p, r, f = prf(*stat[cat])
        print(f"  {cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}  tp={stat[cat][0]} fp={stat[cat][1]} fn={stat[cat][2]}")
    print(f"  macro F1 = {macro:.3f}")
    print(f"  时机：当期 {timing[0]}｜提前 {timing[1]}｜延迟 {timing[2]}｜漏检 {timing[3]}｜误报 {timing[4]}")

    out = OUT_DIR / "llm_judge_result.json"
    out.write_text(json.dumps(
        {"samples": all_samples, "aggregated": onset_map, "agreement": agree_map},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
