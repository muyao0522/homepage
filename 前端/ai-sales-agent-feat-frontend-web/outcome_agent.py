# -*- coding: utf-8 -*-
"""Agent B - 结局预测模块（v3.2 收口版：防过拟合 + 规则定结局/LLM做解释 + FactGuard）"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

VALID_OUTCOMES = {"赢单", "丢单", "停滞", "暂停", "延期"}
VALID_STATUS = {"present", "uncertain", "absent"}
VALID_LEVEL = {"low", "medium", "high", "critical"}
REQUIRED_CATS = ("budget", "decision_chain", "competition", "timeline", "relationship")

FORBIDDEN_CLAIMS = {
    "budget": ("预算已批", "预算已落实", "资金已批准", "已获财务批复"),
    "decision_chain": ("决策已定", "高层已拍板", "审批已全部通过"),
    "competition": ("客户已选我们", "已确定中标", "没有任何竞争对手"),
}

CACHE_PATH = Path(__file__).resolve().parent / ".llm_outcome_cache.json"
_CACHE: dict[str, dict] | None = None


def _load_dotenv_if_exists() -> None:
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv_if_exists()


def validate_risk_snapshot(snapshot: dict) -> None:
    """入口门禁：校验上游 RiskSnapshot 是否符合 risk.schema.json"""
    for field in ("case_id", "seq", "context", "risks"):
        if field not in snapshot:
            raise ValueError(f"RiskSnapshot 缺少字段: {field}")
    if not isinstance(snapshot["case_id"], str) or not snapshot["case_id"]:
        raise ValueError(f"RiskSnapshot.case_id 非法: {snapshot['case_id']}")
    if not isinstance(snapshot["seq"], int) or snapshot["seq"] < 1:
        raise ValueError(f"RiskSnapshot.seq 非法: {snapshot['seq']}")
    risks = snapshot["risks"]
    for cat in REQUIRED_CATS:
        if cat not in risks:
            raise ValueError(f"RiskSnapshot.risks 缺少类别: {cat}")
        if risks[cat].get("status") not in VALID_STATUS:
            raise ValueError(f"{cat}.status 非法: {risks[cat].get('status')}")
        if risks[cat].get("level") not in VALID_LEVEL:
            raise ValueError(f"{cat}.level 非法: {risks[cat].get('level')}")


def validate_outcome_output(result: dict) -> None:
    """出口门禁：严格校验输出是否符合 outcome.schema.json"""
    if not isinstance(result.get("case_id"), str) or not result["case_id"]:
        raise ValueError(f"case_id 非法: {result.get('case_id')}")
    if not isinstance(result.get("seq"), int) or result["seq"] < 1:
        raise ValueError(f"seq 非法: {result.get('seq')}")
    if result.get("pred_outcome") not in VALID_OUTCOMES:
        raise ValueError(f"pred_outcome 非法: {result.get('pred_outcome')}")
    prob = result.get("prob_win")
    if prob is not None and not (0.0 <= float(prob) <= 1.0):
        raise ValueError(f"prob_win 超出 [0, 1]: {prob}")


def fact_guard_drivers(risks: dict, drivers: list[str], fallback: list[str]) -> list[str]:
    """FactGuard 治理层：拦截与 RiskSnapshot 矛盾的重大事实虚构。"""
    cleaned = []
    for text in drivers:
        violated = False
        for cat, bad_phrases in FORBIDDEN_CLAIMS.items():
            if risks[cat].get("status") != "absent" and any(p in text for p in bad_phrases):
                violated = True
                break
        if not violated and text.strip():
            cleaned.append(text.strip())
    return cleaned or fallback


def _earliest_evidence_seq(risk_item: dict) -> int | None:
    seqs = [
        e["seq"]
        for e in risk_item.get("evidence", [])
        if isinstance(e, dict) and isinstance(e.get("seq"), int)
    ]
    return min(seqs) if seqs else None


def _rule_predict(risk_snapshot: dict) -> dict:
    """第一层：可解释结构化规则骨架（已移除硬编码 seq 阈值，防过拟合）。"""
    case_id = risk_snapshot["case_id"]
    seq = int(risk_snapshot["seq"])
    risks = risk_snapshot["risks"]
    context = risk_snapshot.get("context") or {}
    stage = context.get("stage", "")
    cadence = context.get("cadence") or {}
    days_since_first = cadence.get("days_since_first", 0) or 0

    def status(cat: str) -> str:
        return risks[cat].get("status", "absent")

    def level(cat: str) -> str:
        return risks[cat].get("level", "low")

    present = [k for k in REQUIRED_CATS if status(k) == "present"]
    uncertain = [k for k in REQUIRED_CATS if status(k) == "uncertain"]
    high_or_crit = [k for k in REQUIRED_CATS if level(k) in ("high", "critical")]
    crit = [k for k in REQUIRED_CATS if level(k) == "critical"]

    # 相对进度比例 + 业务强竞争信号（不依赖固定 seq 数字）
    comp_onset = _earliest_evidence_seq(risks["competition"])
    comp_quotes = " ".join(str(e.get("quote", "")) for e in risks["competition"].get("evidence", []))
    strong_comp_signal = any(w in comp_quotes for w in ("低价", "POC", "高层", "选型", "比价", "中标"))
    early_comp = (
        status("competition") == "present"
        and (
            (comp_onset is not None and seq > 0 and (comp_onset / seq) <= 0.45)
            or strong_comp_signal
        )
    )

    if status("relationship") == "present" and level("relationship") in ("high", "critical"):
        pred, prob, driver = "停滞", 0.20, "客户关系出现高/严重风险，内部推进动力不足"

    elif status("timeline") == "present" and level("timeline") == "critical":
        pred, prob, driver = "丢单", 0.08, "时间进度严重失控，关键节点无法满足"

    elif status("budget") == "present" and level("budget") in ("high", "critical"):
        pred, prob, driver = "延期", 0.30, "预算明确受阻（跨年/未批），项目大概率延后"

    elif len(crit) >= 2:
        if early_comp or stage == "商务合同":
            pred, prob, driver = "丢单", 0.10, "多维严重风险并发，且存在强竞争信号或合同阶段受阻"
        else:
            pred, prob, driver = "暂停", 0.28, "中后期出现严重阻塞但无早期强竞争，倾向暂停"

    elif len(high_or_crit) >= 1:
        pred = "暂停"
        prob = 0.32 if len(high_or_crit) >= 2 else 0.42
        driver = f"存在高风险阻塞项（{', '.join(high_or_crit)}），需先扫清障碍"

    else:
        if len(present) >= 3:
            if "relationship" in present:
                pred, prob, driver = "停滞", 0.25, "多维风险并发且涉及客户关系"
            elif "budget" in present:
                pred, prob, driver = "延期", 0.32, "多维风险并发且涉及预算受阻"
            else:
                pred, prob, driver = "丢单", 0.20, "三类及以上风险同时存在"
        else:
            med_cnt = sum(1 for k in REQUIRED_CATS if level(k) == "medium")
            stage_bonus = {"需求确认": 0.0, "方案探讨": 0.04, "价值验证": 0.08, "商务合同": 0.14}.get(stage, 0.0)
            pred = "赢单"
            prob = min(0.95, max(0.45, 0.72 + stage_bonus - 0.07 * med_cnt - 0.04 * len(present)))
            driver = "当前暂无高/严重风险，推进整体可控"

    if days_since_first < 30 or len(uncertain) >= 3 or (len(present) == 0 and stage in ("需求确认", "")):
        confidence = "low"
    elif len(high_or_crit) >= 1 or stage in ("价值验证", "商务合同"):
        confidence = "high"
    else:
        confidence = "medium"

    return {
        "case_id": case_id,
        "seq": seq,
        "pred_outcome": pred,
        "prob_win": round(float(prob), 3),
        "confidence": confidence,
        "drivers": [driver],
        "source": "rule",
    }


def _get_cache() -> dict[str, dict]:
    global _CACHE
    if _CACHE is None:
        if CACHE_PATH.exists():
            try:
                _CACHE = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except Exception:
                _CACHE = {}
        else:
            _CACHE = {}
    return _CACHE


def _save_cache() -> None:
    if _CACHE is not None:
        CACHE_PATH.write_text(json.dumps(_CACHE, ensure_ascii=False, indent=2), encoding="utf-8")


def _call_llm(risk_snapshot: dict, rule_hint: dict | None) -> dict | None:
    """调用 OpenAI 兼容国产大模型 API（temperature=0.0），支持本地缓存与 3 次自动重试。"""
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("LLM_MODEL", "deepseek-flash").strip()
    if not api_key:
        return None

    mode_tag = "hybrid_explain_v32" if rule_hint else "llm_only"
    payload_for_hash = {
        "model": model,
        "mode": mode_tag,
        "context": risk_snapshot.get("context"),
        "risks": risk_snapshot.get("risks"),
        "hint": rule_hint.get("pred_outcome") if rule_hint else None,
    }
    cache_key = hashlib.sha256(
        json.dumps(payload_for_hash, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    cache = _get_cache()
    if cache_key in cache:
        return cache[cache_key]

    if rule_hint:
        system_prompt = (
            "你是 B2B 商机诊断解释专家。结构化规则引擎已锁定当前商机的结局预测，你的职责是基于给定 RiskSnapshot "
            "里的真实 evidence 原话与 gaps，提炼 2 条精准、可追溯的驱动因素（drivers）并评估置信档（low/medium/high）。\n"
            "严禁编造 RiskSnapshot 中不存在的事实（如预算风险非 absent 时严禁声称预算已批）。\n"
            '严格输出 JSON：{"confidence": "low/medium/high", "drivers": ["驱动因素1（引用依据）", "驱动因素2"]}'
        )
        user_content = json.dumps({
            "locked_outcome": rule_hint["pred_outcome"],
            "prob_win": rule_hint["prob_win"],
            "context": risk_snapshot.get("context"),
            "risks": risk_snapshot.get("risks"),
        }, ensure_ascii=False)
    else:
        system_prompt = (
            "你是 B2B 商机结局预测专家。你只能依据给定的 RiskSnapshot（五类业务风险与阶段节奏）进行判断，"
            "严禁编造 RiskSnapshot 中不存在的事实。\n"
            "五类合法结局：赢单、丢单、停滞、暂停、延期。\n"
            '严格输出 JSON：{"pred_outcome": "五类之一", "prob_win": 0到1小数, "confidence": "low/medium/high", "drivers": ["依据1", "依据2"]}'
        )
        user_content = json.dumps({
            "context": risk_snapshot.get("context"),
            "risks": risk_snapshot.get("risks"),
        }, ensure_ascii=False)

    body = json.dumps({
        "model": model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Connection": "close",
        },
        method="POST",
    )

    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"].strip()
            if content.startswith("```"):
                content = content.strip("`").lstrip("json").strip()
            parsed = json.loads(content)
            conf = parsed.get("confidence", "medium")
            if conf not in ("low", "medium", "high"):
                conf = "medium"
            drivers = parsed.get("drivers") or []
            if not isinstance(drivers, list):
                drivers = [str(drivers)]

            if rule_hint:
                out = {"confidence": conf, "drivers": [str(d) for d in drivers[:3]]}
            else:
                if parsed.get("pred_outcome") not in VALID_OUTCOMES:
                    return None
                prob = float(parsed.get("prob_win", 0.5))
                if not (0.0 <= prob <= 1.0):
                    return None
                out = {
                    "pred_outcome": parsed["pred_outcome"],
                    "prob_win": round(prob, 3),
                    "confidence": conf,
                    "drivers": [str(d) for d in drivers[:3]],
                }
            cache[cache_key] = out
            _save_cache()
            return out
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
            KeyError,
            ValueError,
            json.JSONDecodeError,
        ):
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            return None
    return None


def _is_boundary_case(risk_snapshot: dict, rule_res: dict) -> bool:
    """高危或非赢单关键样本调用 LLM 生成高质量证据驱动因素。"""
    risks = risk_snapshot["risks"]
    high_or_crit = [k for k in REQUIRED_CATS if risks[k].get("level") in ("high", "critical")]
    return len(high_or_crit) >= 2 or rule_res["pred_outcome"] != "赢单"


def predict_outcome(risk_snapshot: dict) -> dict:
    """只读取 RiskSnapshot，返回严格符合 outcome.schema.json 的结果。"""
    validate_risk_snapshot(risk_snapshot)
    mode = os.getenv("OUTCOME_MODE", "hybrid").strip().lower()
    rule_res = _rule_predict(risk_snapshot)

    final_res = dict(rule_res)
    if mode == "llm_only":
        llm_res = _call_llm(risk_snapshot, rule_hint=None)
        if llm_res:
            final_res.update(llm_res)
            final_res["source"] = "llm_only"
    elif mode == "hybrid" and _is_boundary_case(risk_snapshot, rule_res):
        # 规则锁定 pred_outcome 与 prob_win，大模型专注生成高质量 drivers 与 confidence
        llm_res = _call_llm(risk_snapshot, rule_hint=rule_res)
        if llm_res:
            final_res["drivers"] = llm_res["drivers"]
            final_res["confidence"] = llm_res["confidence"]
            final_res["source"] = "hybrid_llm"

    final_res["drivers"] = fact_guard_drivers(
        risk_snapshot["risks"], final_res.get("drivers", []), rule_res["drivers"]
    )
    validate_outcome_output(final_res)
    return final_res