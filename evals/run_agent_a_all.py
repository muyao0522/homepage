# -*- coding: utf-8 -*-
"""逐案例运行 Agent A 并缓存快照，失败自动重试，可断点续跑。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agentA"))

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
OUT = ROOT / "runs" / "current"


def config_env() -> None:
    cfg = json.loads((ROOT / "runtime" / "model_config.json").read_text(encoding="utf-8"))
    os.environ.setdefault("DEEPSEEK_API_KEY", cfg.get("apiKey", ""))
    os.environ.setdefault("DEEPSEEK_BASE_URL", cfg.get("baseUrl", "https://api.deepseek.com"))
    os.environ.setdefault("DEEPSEEK_MODEL", cfg.get("model", "deepseek-chat"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--retries", type=int, default=4)
    args = parser.parse_args()
    config_env()

    from src.risk_core.agent_judge import candidates_for_case, judge_case

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for case_dir in sorted(DATA.glob("case_*")):
        case = case_dir.name
        target = OUT / f"{case}.jsonl"
        if target.exists() and not args.force:
            print(f"[skip] {case} 已存在", flush=True)
            continue
        for attempt in range(1, args.retries + 1):
            started = time.time()
            try:
                result = judge_case(case_dir, candidates_for_case(case_dir))
                with target.open("w", encoding="utf-8") as handle:
                    for snapshot in result["snapshots"]:
                        handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
                manifest[case] = {
                    "frames": len(result["snapshots"]),
                    "calls": result.get("calls"),
                    "audit": result.get("audit"),
                    "elapsed": round(time.time() - started, 1),
                }
                print(
                    f"[ok] {case} frames={len(result['snapshots'])} "
                    f"calls={result.get('calls')} {round(time.time()-started,1)}s",
                    flush=True,
                )
                break
            except Exception as exc:  # noqa: BLE001
                message = str(exc)
                print(f"[retry {attempt}/{args.retries}] {case}: {message}", flush=True)
                balance_error = "402" in message or "Insufficient Balance" in message
                if attempt == args.retries or balance_error:
                    manifest[case] = {"error": message[:300]}
                    break
                time.sleep(10 * attempt)
        (OUT / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
