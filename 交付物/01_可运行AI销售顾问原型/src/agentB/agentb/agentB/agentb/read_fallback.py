import json
from pathlib import Path

d = json.loads(Path("fallback_result.json").read_text(encoding="utf-8"))
data = d["data"]
meta = data["meta"]["strategy_llm"]

print("ok:", d["ok"])
print("used:", meta["used"])
print("fallback:", meta["fallback"])
print("error:", meta["error"])
print("band:", meta["confidence"]["band"])
print("strategies:", len(data["strategy"]["strategies"]))
print("validation:", data["validation"])
