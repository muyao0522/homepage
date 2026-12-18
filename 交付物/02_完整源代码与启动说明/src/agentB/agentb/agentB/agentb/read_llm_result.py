import json
from pathlib import Path

d = json.loads(Path("llm_result.json").read_text(encoding="utf-8"))
data = d["data"]
meta = data["meta"]["strategy_llm"]
s = data["strategy"]
audit = meta.get("claim_audit") or {}

print("ok:", d["ok"])
print("used:", meta["used"])
print("fallback:", meta["fallback"])
print("error:", meta["error"])
print("prompt_version:", meta["prompt_version"])
print("samples:", meta["samples"])
print("agreement:", meta["agreement"])
print("band:", meta["confidence"]["band"], meta["confidence"]["score"])
print("validation:", data["validation"])
print("mode:", s["mode"])
print("why_main:", s["main_risk"]["why_main"])
print("ids:", [(x["id"], x["archetype"]) for x in s["strategies"]])

print("\n--- claim audit ---")
print("audit.ok:", audit.get("ok"))
print("audit.total:", audit.get("total"))
print("audit.supported:", audit.get("supported"))
print("ignored_claims:", audit.get("ignored_claims"))
print("template_or_assumption_claims:", audit.get("template_or_assumption_claims"))
print("verifiable_claims:", audit.get("verifiable_claims"))
semantic = audit.get("semantic") or {}
print("semantic.ok:", semantic.get("ok"))
print("semantic.total:", semantic.get("total"))
print("semantic.supported:", semantic.get("supported"))
print("semantic.unsupported:", semantic.get("unsupported"))
print("semantic.uncertain:", semantic.get("uncertain"))
print("\n--- verdicts ---")
for item in semantic.get("verdicts", []):
    print(item)
