#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
risk_agent.py
=============
逐 seq 的商机风险诊断 Agent（单文件、命令行、仅依赖 Python 标准库）。

它做什么
--------
1. 读取某个 case 的 features.jsonl；
2. 从第 1 个 seq 开始逐条推进：每次把「截至当前 seq 的全部快照」和
   「此前所有 seq 的风险输出」一起发给 DeepSeek；
3. 要求模型按固定文本格式输出当前 seq 的五类业务风险；
4. 把每个 seq 的风险内容写入一个文本文件（默认 <case_id>_risk_content.txt），
   同时仍然打印到标准输出，便于边跑边看。

设计约束
--------
- 只依赖 Python 标准库（不依赖 openai / python-dotenv），可直接运行；
- 默认只新增一个结果文本文件，不修改或删除项目里的现有文件；
  如果目标文件已存在，默认拒绝覆盖，需要显式加 --overwrite；
- API 配置从脚本同目录的 .env（或当前目录的 .env）读取：
      DEEPSEEK_API_KEY
      DEEPSEEK_BASE_URL   （可省略，默认 https://api.deepseek.com）
      DEEPSEEK_MODEL      （可省略，默认 deepseek-flash）
- 已存在的同名环境变量优先于 .env，便于临时覆盖；
- 请求显式设置 thinking=disabled：deepseek-flash 的思考 token 会计入
  max_tokens，思考过长时 content 可能为空。

用法
----
python risk_agent.py 01_训练集/case_01
python risk_agent.py 01_训练集/case_01/features.jsonl
python risk_agent.py case_06
python risk_agent.py case_06 --output my_risks.txt
python risk_agent.py case_01 --dry-run          # 只打印第 1 次请求，不调用 API

输出
----
每个 seq 固定输出五个区块（预算、决策链、竞争、时间进度、客户关系），
即使某类没有风险也输出 absent 区块，保证状态、等级、依据、缺口四个字段
在每个区块里都出现。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 五类业务风险的固定顺序；输出必须按这个顺序给出，方便人工检查和后续解析。
CATEGORIES = ("预算", "决策链", "竞争", "时间进度", "客户关系")

# 每个风险区块必须出现的四个字段（“类型”也要求，但单独统计区块数）。
REQUIRED_LABELS = ("类型：", "状态：", "等级：", "依据：", "缺口：")

# DeepSeek 的默认接口地址和模型；.env 没填时使用。
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"

# 这些 HTTP 状态码通常是瞬时的，值得重试；401/403/400 等直接报错。
RETRY_HTTP_STATUS = {429, 500, 502, 503, 504}
MAX_RETRIES = 2                 # 首次请求 + 最多 2 次重试
REQUEST_TIMEOUT = 120           # 单次请求超时（秒）
TEMPERATURE = 0.2               # 低温度，减少五类风险判断的随机漂移
MAX_TOKENS = 4096               # 五个区块足够；留足余量，避免输出被截断

# ---------------------------------------------------------------------------
# System Prompt：人设、风险口径、输出格式、判断原则
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """你，融汇、客观、理性、专业的销售/采购经理，洞察人性和项目的客观实在。

【任务】
你会看到一个 B2B 商机从第 1 个 seq 到当前 seq 的全部拜访变化，以及此前每个 seq 的风险输出。
请判断「当前 seq 这个时点」存在的五类业务风险，并输出风险内容。

【五类业务风险】
| 类型 | 先问什么 | 有风险的样子 | 不能算 |
|---|---|---|---|
| 预算 | 钱从哪出、谁批、批到哪一步？ | 只说有预算、没有额度/上会时间；跨年；冻结 | 把客户热情当成预算已批 |
| 决策链 | 能拍板的人见了吗？评审/采购/法务走到哪？ | 只见执行岗；评审未排期；决策人回避；流程加了一道 | 把业务负责人支持当成决策已定 |
| 竞争 | 客户还在看别家吗？ | 竞品接触、POC、比价、自研声音 | 提过竞品就算风险；或没听说就当没竞争 |
| 时间进度 | 客户要的时间，条件来得及吗？ | 范围变大、里程碑后移、会议连续取消 | 只看单条，不跟前面比 |
| 客户关系 | 关键人还在推吗？ | 关键人调岗、口头支持不落地、响应变慢 | 关系好就等于没风险 |

技术验证失败、OCR/ASR、系统集成、架构、数据安全合规不属于五类业务风险；
只能作为事实背景，不能写成独立风险类别。

【输出格式】
对当前 seq 固定输出五个区块，顺序为：预算、决策链、竞争、时间进度、客户关系。
每个区块严格使用下面的五行格式，区块之间空一行：

类型：预算
状态：present
等级：high
依据：seq 12「预算要推迟到下一季度」
缺口：预算额度 / 上会日期 / 审批人

字段说明：
- 状态：present（有明确风险）/ uncertain（有迹象但证据不足）/ absent（本时点无明显风险）。
- 等级：low / medium / high / critical。
- 依据：必须引用历史中的 seq 编号和该 seq 的事实或原话；优先使用该 seq 的 changes[].evidence 或 new_facts 原文；可以引用更早的 seq，不必局限于当前 seq；多条用“；”分隔；没有依据写“无”。
- 缺口：还需要确认的信息，用“ / ”分隔；没有写“无”。
- 五个区块都必须输出，不能只输出有风险的类别；absent 也要完整写出“状态、等级、依据、缺口”。
- 不要输出解释、前言、总结、Markdown 代码块或 JSON；只输出风险内容。

【判断原则】
1. 只依据给出的历史，不补充输入没有提供的事实。
2. 必须结合此前所有 seq 的变化，不要只看当前 seq；注意趋势、反复、前后矛盾和长期缺口。
3. 技术问题只能作为背景事实，不能写成第六类风险。
4. 不要把客户热情当成预算已批；不要把业务负责人支持当成决策已定；不要因为提过竞品就认定竞争风险，也不要因为没听说就认为没有竞争；不要因为关系好就认为没有关系风险。
5. 区分“客户口头支持、技术认可、正式审批、已签约”等不同事实状态，不要把口头支持写成已确认。
6. 依据要具体到 seq，不要编造 seq 或原话。
7. 此前的风险输出是历史判断，不是不可更改的结论；如果后续事实推翻了它，以当前 seq 的证据为准进行修正。
8. 当前 seq 的风险可以由更早的 seq 触发，依据可以引用更早的 seq，不要只盯当前这一行。
"""


# ---------------------------------------------------------------------------
# 输入：.env、case 定位、features 读取
# ---------------------------------------------------------------------------

def load_env() -> Path | None:
    """读取脚本同目录或当前目录的 .env，返回实际使用的文件路径。

    只做最小解析：KEY=VALUE、可选 export 前缀、可选成对引号。
    已存在的环境变量优先，避免 .env 意外覆盖命令行注入的配置。
    """
    here = Path(__file__).resolve().parent
    seen: set[Path] = set()

    for candidate in (here / ".env", Path.cwd() / ".env"):
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved in seen or not candidate.is_file():
            continue
        seen.add(resolved)

        try:
            text = candidate.read_text(encoding="utf-8-sig")
        except OSError as exc:
            print(f"    [警告] 无法读取 {candidate}：{exc}", file=sys.stderr)
            continue

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            # 去掉成对的单/双引号，例如 DEEPSEEK_MODEL="deepseek-chat"
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)
        return candidate

    return None


def resolve_features(arg: str) -> Path:
    """把命令行参数解析成 features.jsonl 的路径。

    支持三种写法：
      1. case 目录：       01_训练集/case_01
      2. features 文件：   01_训练集/case_01/features.jsonl
      3. 纯 case_id：     case_06（自动在 01_训练集 / 02_学生测试集 下查找）
    """
    raw = Path(arg).expanduser()
    here = Path(__file__).resolve().parent

    # 先按“路径”尝试：cwd 相对路径、脚本目录相对路径。
    for candidate in (raw, here / raw):
        if candidate.is_dir():
            candidate = candidate / "features.jsonl"
        if candidate.is_file():
            return candidate.resolve()

    # 再按 case_id 尝试：在当前目录和脚本目录下搜索两个数据集目录。
    case_id = arg.strip().rstrip("/")
    for root in (Path.cwd(), here):
        for split in ("01_训练集", "02_学生测试集"):
            candidate = root / split / case_id / "features.jsonl"
            if candidate.is_file():
                return candidate.resolve()

    raise FileNotFoundError(
        f"找不到 {arg!r} 对应的 features.jsonl。"
        "请传 case 目录、features.jsonl 路径或 case_id（例如 case_06）。"
    )


def read_rows(path: Path) -> list[dict]:
    """读取并校验 features.jsonl，按 seq 升序返回。"""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"读取失败：{path}（{exc}）") from exc

    rows: list[dict] = []
    for lineno, line in enumerate(lines, 1):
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
            raise ValueError(f"{path} 第 {lineno} 行 seq 不是整数：{row['seq']!r}") from exc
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

    return rows


# ---------------------------------------------------------------------------
# Prompt 构造：每次带上“全部历史 + 全部旧输出”
# ---------------------------------------------------------------------------

def build_messages(rows: list[dict], outputs: list[str], index: int) -> list[dict]:
    """构造第 index 个 seq 的请求。

    rows[:index + 1] 是截至当前 seq 的全部快照；
    outputs 是此前每个 seq 的风险输出（已带 seq 标题）。
    """
    current = rows[index]
    case_id = current.get("case_id")
    seq = current.get("seq")
    date = current.get("date", "未知")
    stage = current.get("stage_after", "未知")

    # 原始 JSONL 一行一条，最忠实于数据，也方便模型看到全部字段。
    history = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows[: index + 1])
    prior_outputs = "\n\n".join(outputs) if outputs else "（无，当前是第 1 个 seq）"

    user_prompt = f"""【商机】
case_id：{case_id}
当前 seq：{seq}
当前日期：{date}
当前阶段：{stage}

【截至当前 seq 的全部拜访变化】
以下每行是一个 seq 的 JSON 快照，从第 1 个 seq 到当前 seq：
{history}

【此前各 seq 的风险输出】
{prior_outputs}

【本次任务】
请只针对当前 seq（seq {seq}）输出五类业务风险内容。
必须基于上面的全部历史判断，不要只看当前这一条；不要机械重复此前 seq 的内容。
此前的输出只是历史判断；如果新事实改变了判断，以当前 seq 的证据为准。
严格按 system prompt 规定的五个区块格式输出，不要输出任何额外解释。"""

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


# ---------------------------------------------------------------------------
# DeepSeek 调用（标准库实现，带有限重试）
# ---------------------------------------------------------------------------

def api_endpoint(base_url: str) -> str:
    """把 base_url 拼成 chat/completions 地址，兼容有无 /v1 的写法。"""
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def post_chat(
    messages: list[dict],
    api_key: str,
    base_url: str,
    model: str,
) -> dict:
    """向 DeepSeek 的 OpenAI 兼容接口发一次 POST，返回解析后的 JSON。"""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        "stream": False,
        # deepseek-flash 默认可能开启思考，思考 token 会计入 max_tokens；
        # 思考过长时 content 可能为空。本任务不需要思考链，显式关闭。
        "thinking": {"type": "disabled"},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        api_endpoint(base_url),
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "risk-agent/1.0",
        },
    )

    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        raw = response.read().decode("utf-8", "replace")

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"DeepSeek 返回非 JSON：{raw[:500]}") from exc

    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(f"DeepSeek 返回错误：{result['error']}")
    return result


def call_model(
    messages: list[dict],
    api_key: str,
    base_url: str,
    model: str,
) -> dict:
    """带重试的模型调用：只对瞬时错误重试，鉴权/参数错误立即失败。"""
    last_error = ""

    for attempt in range(MAX_RETRIES + 1):
        try:
            return post_chat(messages, api_key, base_url, model)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            last_error = f"HTTP {exc.code}：{detail[:800]}"
            if exc.code in RETRY_HTTP_STATUS and attempt < MAX_RETRIES:
                wait = 2 ** attempt
                print(f"    [重试] {last_error}；{wait}s 后重试", file=sys.stderr)
                time.sleep(wait)
                continue
            if exc.code == 401:
                last_error += "（请检查 DEEPSEEK_API_KEY 是否正确）"
            raise RuntimeError(f"DeepSeek 请求失败：{last_error}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
            if attempt < MAX_RETRIES:
                wait = 2 ** attempt
                print(f"    [重试] {last_error}；{wait}s 后重试", file=sys.stderr)
                time.sleep(wait)
                continue
            raise RuntimeError(f"DeepSeek 请求失败：{last_error}") from exc

    raise RuntimeError(f"DeepSeek 请求失败：{last_error}")


def extract_content(response: dict) -> tuple[str, dict]:
    """从响应中取出 message.content，并返回 usage（如果有）。

    deepseek-flash 在思考模式下会返回 reasoning_content；如果 max_tokens
    被思考过程耗尽，content 可能为空。这里把关键诊断信息带进错误消息，
    避免只看到一句“空内容”。
    """
    choices = response.get("choices") or []
    if not choices:
        raise RuntimeError(
            "DeepSeek 响应缺少 choices："
            + json.dumps(response, ensure_ascii=False)[:500]
        )

    choice = choices[0] or {}
    message = choice.get("message") or {}
    content = message.get("content")

    # 少数兼容接口会把 content 返回成分段列表；这里拼成纯文本。
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        content = "".join(parts)

    finish_reason = choice.get("finish_reason")
    if not isinstance(content, str) or not content.strip():
        reasoning = message.get("reasoning_content")
        reasoning_len = len(reasoning) if isinstance(reasoning, str) else 0
        usage = response.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = details.get("reasoning_tokens", "?")
        raise RuntimeError(
            "DeepSeek 返回了空内容"
            f"（finish_reason={finish_reason!r}，reasoning_tokens={reasoning_tokens}，"
            f"reasoning_content 长度={reasoning_len}）。"
            "本程序已显式设置 thinking=disabled；如果仍然出现，请检查模型名，"
            "或适当增大 max_tokens。"
        )

    if finish_reason and finish_reason != "stop":
        print(f"    [警告] finish_reason={finish_reason}，输出可能被截断", file=sys.stderr)

    usage = response.get("usage") or {}
    return content, usage


def clean_content(text: str) -> str:
    """去掉模型偶尔加上的 Markdown 代码围栏，保留正文。"""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def check_content(text: str, seq: object) -> None:
    """轻量检查：只告警，不篡改模型输出。

    按“类型：”切块，检查是否正好五个区块，以及每个区块里是否都有
    状态、等级、依据、缺口四个字段。
    """
    blocks = text.split("类型：")[1:]
    if len(blocks) != len(CATEGORIES):
        print(
            f"    [警告] seq {seq}: 风险区块数为 {len(blocks)}，期望 {len(CATEGORIES)}",
            file=sys.stderr,
        )
    for block_index, block in enumerate(blocks, 1):
        for label in REQUIRED_LABELS[1:]:
            if label not in block:
                print(
                    f"    [警告] seq {seq}: 第 {block_index} 个风险区块缺少字段“{label}”",
                    file=sys.stderr,
                )


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------

def output_header(case_id: str, features_path: Path, model: str) -> str:
    """结果文件的头部信息。"""
    return (
        f"商机风险诊断：{case_id}\n"
        f"数据文件：{features_path}\n"
        f"模型：{model}\n"
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"{'=' * 72}\n\n"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="逐 seq 读取 features.jsonl，调用 DeepSeek 输出五类商机风险内容。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python risk_agent.py 01_训练集/case_01\n"
            "  python risk_agent.py case_06\n"
            "  python risk_agent.py case_06 --output my_risks.txt\n"
            "  python risk_agent.py case_01 --dry-run\n"
        ),
    )
    parser.add_argument(
        "case",
        help="case 目录、features.jsonl 路径或 case_id（例如 case_06）",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="结果文本文件路径；省略时默认 <case_id>_risk_content.txt",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="允许覆盖已存在的输出文件",
    )
    parser.add_argument(
        "--model",
        help="覆盖 .env 中的 DEEPSEEK_MODEL",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印第 1 个 seq 的请求内容，不调用 API",
    )
    args = parser.parse_args()

    # 1. 读取 case 的 features。
    try:
        features_path = resolve_features(args.case)
        rows = read_rows(features_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    case_id = str(rows[0]["case_id"])
    print(f"case：{case_id}", file=sys.stderr)
    print(f"features：{features_path}", file=sys.stderr)
    print(f"seq 数：{len(rows)}（seq {rows[0]['seq']} → {rows[-1]['seq']}）", file=sys.stderr)

    # dry-run 只构造第 1 个请求，方便检查 prompt 和历史拼接，不需要 API Key。
    if args.dry_run:
        messages = build_messages(rows, [], 0)
        print("===== DRY RUN：第 1 个 seq 的请求 =====")
        print("[system]\n" + messages[0]["content"])
        print("\n[user]\n" + messages[1]["content"])
        return 0

    # 2. 读取 API 配置。
    env_path = load_env()
    api_key = (os.getenv("DEEPSEEK_API_KEY") or "").strip()
    base_url = (os.getenv("DEEPSEEK_BASE_URL") or "").strip() or DEFAULT_BASE_URL
    model = (args.model or os.getenv("DEEPSEEK_MODEL") or "").strip() or DEFAULT_MODEL

    if env_path:
        print(f".env：{env_path}", file=sys.stderr)
    if not api_key:
        print("错误：DEEPSEEK_API_KEY 为空或未配置。", file=sys.stderr)
        print(
            f"请把 .env 放在 {Path(__file__).resolve().parent} 或当前目录，并填写：",
            file=sys.stderr,
        )
        print("  DEEPSEEK_API_KEY=sk-...", file=sys.stderr)
        print("  DEEPSEEK_BASE_URL=https://api.deepseek.com", file=sys.stderr)
        print("  DEEPSEEK_MODEL=deepseek-flash", file=sys.stderr)
        return 2

    print(f"模型：{model}；接口：{api_endpoint(base_url)}", file=sys.stderr)

    # 3. 结果文本文件：默认写到当前目录的 <case_id>_risk_content.txt。
    #    仍然打印到 stdout；默认拒绝覆盖已有文件，避免误删/误改。
    output_path = args.output or (Path.cwd() / f"{case_id}_risk_content.txt")
    if output_path.exists() and not args.overwrite:
        print(
            f"错误：输出文件已存在：{output_path}；如要覆盖请加 --overwrite",
            file=sys.stderr,
        )
        return 2
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_handle = output_path.open("w", encoding="utf-8")
    except OSError as exc:
        print(f"错误：无法写入 {output_path}：{exc}", file=sys.stderr)
        return 2
    output_handle.write(output_header(case_id, features_path, model))
    output_handle.flush()
    print(f"结果文件：{output_path.resolve()}", file=sys.stderr)

    # 4. 逐 seq 推进：每次请求都包含 rows[:index+1] 和此前全部 outputs。
    outputs: list[str] = []
    current_seq: object = None
    try:
        for index, row in enumerate(rows):
            current_seq = row.get("seq")
            print(f"[{index + 1}/{len(rows)}] 请求 seq {current_seq} ...", file=sys.stderr)

            messages = build_messages(rows, outputs, index)
            response = call_model(messages, api_key, base_url, model)
            content, usage = extract_content(response)
            content = clean_content(content)
            check_content(content, current_seq)

            # 带 seq 标题存入历史；下一次请求的“此前输出”会包含它。
            outputs.append(f"【seq {current_seq} 的风险输出】\n{content}")

            block = (
                f"===== seq {current_seq} | {row.get('date', '')} | "
                f"{row.get('stage_after', '')} =====\n{content}\n"
            )
            print(block, flush=True)
            if output_handle:
                output_handle.write(block + "\n")
                output_handle.flush()

            if usage:
                print(
                    "    tokens: prompt={prompt}, completion={completion}".format(
                        prompt=usage.get("prompt_tokens", "?"),
                        completion=usage.get("completion_tokens", "?"),
                    ),
                    file=sys.stderr,
                )

    except KeyboardInterrupt:
        print(f"\n已中断：完成 {len(outputs)}/{len(rows)} 个 seq。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\n错误：处理 seq {current_seq} 时失败：{exc}", file=sys.stderr)
        if output_handle:
            print(f"已保留部分输出：{output_path}", file=sys.stderr)
        return 1
    finally:
        if output_handle:
            output_handle.close()

    print(f"\n完成：{case_id} 共 {len(outputs)} 个 seq。", file=sys.stderr)
    print(f"结果已写入：{output_path.resolve()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
