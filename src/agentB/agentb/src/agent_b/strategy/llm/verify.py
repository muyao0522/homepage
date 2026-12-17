# -*- coding: utf-8 -*-
"""Optional semantic verifier for LLM strategy claims.

The rule audit in ``facts.validate_claim_audit`` checks citation shape.  This
module asks a second LLM pass whether each claim is actually supported by the
cited ledger entries.  It is deliberately isolated from generation: a failed
verification causes a template fallback rather than a partially trusted merge.
"""
from __future__ import annotations

import json
from typing import Any

from ..facts import ledger_for_prompt, ledger_id_map
from .cache import FileJsonCache
from .client import LLMClient, LLMError

VERIFIER_VERSION = "strategy_verify_v1"

SYSTEM_PROMPT = """你是策略声明的事实核查器。你只能使用给定的 Fact Ledger 判断，不得使用外部知识。

对每条 claim，输出：
- supported：引用的 F/G/T 足以支持该 claim；
- unsupported：引用不支持，或 claim 包含 Ledger 之外的事实、数字、日期、实体；
- uncertain：Ledger 信息不足，无法确认。

注意：
1. 不要因为 claim 听起来合理就判 supported；必须能由 citations 直接支持。
2. 如果 claim 是建议/观点而不是事实，只有在其不包含 Ledger 外事实时才判 supported。
3. claim.type 语义：
   - rewrite：若引用同时包含 F/G，必须有 F/G 直接支持；
   - 若只引用 T（模板动作），它是模板改写，不应要求被事实直接支持；
   - assumption 是显式假设，不是事实断言；
   - recommendation 是建议，不是事实断言。
4. `ledger.template` 是策略模板骨架：其中的 target role、prerequisites、suitability、benefits、costs、new_risks、verification、stop_condition 是**策略条件/计划角色**，不是客户已发生的事实。
   - 如果 claim 只是忠实改写 template 中已有的角色/前提/适用条件，判 supported；
   - 如果 claim 把这些条件写成了客户已经成立的事实，判 unsupported；
   - 如果 claim 引入了 template 和 F/G 都没有的新角色、新数字、新日期、新事实，判 unsupported。
5. 不要改写 claim，只做判定。
6. 只输出 JSON：{"verdicts":[{"claim_id":"c1","verdict":"supported|unsupported|uncertain","supporting_ids":["F2"],"reason":"..."}]}
"""


def build_verifier_messages(ledger: dict, claims: list[dict]) -> tuple[str, str]:
    payload = {
        "ledger": ledger_for_prompt(ledger),
        "claims": claims,
    }
    user = f"""## 待核查输入

```json
{json.dumps(payload, ensure_ascii=False, indent=2)}
```

请逐条输出 verdicts，claim_id 必须与输入一致。只输出 JSON。"""
    return SYSTEM_PROMPT, user


def verify_claims_with_llm(
    ledger: dict,
    claims: list[dict],
    client: LLMClient,
    cache: FileJsonCache | None = None,
) -> dict:
    """Return a semantic verification summary.

    On provider/parse failure returns ``ok=False`` with an error string; the
    caller should fall back to the deterministic template.
    """
    if not claims:
        return {
            "ok": False,
            "error": "no claims to verify",
            "total": 0,
            "supported": 0,
            "unsupported": [],
            "uncertain": [],
        }

    system, user = build_verifier_messages(ledger, claims)
    cache_key = None
    if cache is not None:
        cache_key = cache.make_key(
            client.model,
            VERIFIER_VERSION,
            system,
            user,
            extra=f"temperature={getattr(client, 'temperature', None)}",
        )
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and isinstance(cached.get("data"), dict):
            return _summarize(cached["data"], claims, ledger, cache_hit=True)

    try:
        response = client.complete_json(system, user)
    except LLMError as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "total": len(claims),
            "supported": 0,
            "unsupported": [],
            "uncertain": [],
        }
    if not isinstance(response.data, dict):
        return {
            "ok": False,
            "error": "verifier response is not a JSON object",
            "total": len(claims),
            "supported": 0,
            "unsupported": [],
            "uncertain": [],
        }
    if cache is not None and cache_key is not None:
        cache.set(
            cache_key,
            {
                "data": response.data,
                "model": response.model,
                "usage": response.usage,
                "latency_ms": response.latency_ms,
            },
        )
    return _summarize(response.data, claims, ledger, cache_hit=False)


def _summarize(
    data: dict,
    claims: list[dict],
    ledger: dict,
    *,
    cache_hit: bool,
) -> dict:
    expected = {claim.get("claim_id") for claim in claims if claim.get("claim_id")}
    verdicts = data.get("verdicts")
    if not isinstance(verdicts, list):
        return {
            "ok": False,
            "error": "verifier response missing verdicts",
            "total": len(claims),
            "supported": 0,
            "unsupported": [],
            "uncertain": [],
            "cache_hit": cache_hit,
        }

    by_id: dict[str, dict] = {}
    for item in verdicts:
        if not isinstance(item, dict):
            continue
        claim_id = str(item.get("claim_id") or "")
        if claim_id:
            by_id[claim_id] = item

    ledger_ids = set(ledger_id_map(ledger))

    supported = 0
    unsupported: list[str] = []
    uncertain: list[str] = []
    normalized: list[dict] = []
    for claim in claims:
        claim_id = str(claim.get("claim_id") or "")
        item = by_id.get(claim_id)
        if item is None:
            uncertain.append(claim_id)
            normalized.append(
                {"claim_id": claim_id, "verdict": "uncertain", "reason": "missing verdict"}
            )
            continue
        verdict = str(item.get("verdict") or "uncertain").strip().lower()
        if verdict not in ("supported", "unsupported", "uncertain"):
            verdict = "uncertain"
        supporting = item.get("supporting_ids")
        supporting_ids = (
            [str(value).strip() for value in supporting if str(value).strip()]
            if isinstance(supporting, list)
            else []
        )
        if verdict == "supported":
            # A "supported" verdict without a real ledger citation is not
            # evidence; downgrade it rather than trusting the label.
            if not supporting_ids or any(
                value not in ledger_ids for value in supporting_ids
            ):
                verdict = "uncertain"
        if verdict == "supported":
            supported += 1
        elif verdict == "unsupported":
            unsupported.append(claim_id)
        else:
            uncertain.append(claim_id)
        normalized.append(
            {
                "claim_id": claim_id,
                "verdict": verdict,
                "supporting_ids": supporting_ids,
                "reason": str(item.get("reason") or "")[:300],
            }
        )

    missing = expected - set(by_id)
    ok = not unsupported and not uncertain and not missing
    errors: list[str] = []
    if unsupported:
        errors.append(f"unsupported claims: {', '.join(unsupported)}")
    if uncertain:
        errors.append(f"uncertain claims: {', '.join(uncertain)}")
    if missing:
        errors.append(f"missing verdicts: {', '.join(sorted(missing))}")

    return {
        "ok": ok,
        "error": "; ".join(errors) if errors else None,
        "total": len(claims),
        "supported": supported,
        "unsupported": unsupported,
        "uncertain": uncertain,
        "verdicts": normalized,
        "cache_hit": cache_hit,
    }


__all__ = ["VERIFIER_VERSION", "build_verifier_messages", "verify_claims_with_llm"]
