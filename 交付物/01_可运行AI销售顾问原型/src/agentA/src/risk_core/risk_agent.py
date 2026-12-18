#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
risk_agent.py
=============
五类商机风险的判定库（被 agentA/src/judge 调用）。

职责：
- 构造单类风险的 prompt；
- 调用 DeepSeek；
- 解析并校验六行输出；
- 提供状态/确定性/证据校验所需的常量与工具函数。

不包含 CLI、文件落盘和多线程调度；分类候选由同目录 risk_router.py 提供。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import http.client
import urllib.error
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 五类业务风险的固定顺序；每个 seq 按这个顺序组装、输出。
CATEGORIES = ("预算", "决策链", "竞争", "时间进度", "客户关系")

# 合并后的五种风险状态（生命周期）；每个区块的“状态”必须取其中之一。
RISK_STATES = ("出现", "存续", "转变", "消除", "无")

# 恢复旧版的证据确定性维度；每个区块的“确定性”必须取其中之一。
CERTAINTY_VALUES = ("present", "uncertain", "absent")

# 状态与确定性的合法组合：
# - 出现/存续/转变：风险已出现，确定性为 present 或 uncertain，不能是 absent；
# - 无：风险未出现；可以有信息不确定性（uncertain），也可以明确无风险（absent）；
# - 消除：风险已消除，确定性必须是 absent。
STATE_CERTAINTY = {
    "出现": {"present", "uncertain"},
    "存续": {"present", "uncertain"},
    "转变": {"present", "uncertain"},
    "无": {"absent", "uncertain"},
    "消除": {"absent"},
}

# 合法状态转移：上一 seq 的状态 -> 本 seq 允许的状态。
# 说明：
# - 第 1 个 seq 之前视为初始「无」；
# - 「无」允许自环（无 -> 无），表示风险持续未出现；
# - 「消除」之后可以是「无」（继续没有风险）或「出现」（风险重新出现）。
STATE_TRANSITIONS = {
    "无": {"无", "出现"},
    "消除": {"无", "出现"},
    "出现": {"存续", "转变", "消除"},
    "存续": {"存续", "转变", "消除"},
    "转变": {"存续", "转变", "消除"},
}

# 每个风险区块必须出现的字段（顺序即输出顺序）。
REQUIRED_LABELS = ("类型：", "状态：", "确定性：", "等级：", "依据：", "缺口：")

# 每类风险的判断口径；拼进各自的 system prompt，让五个线程各问各的。
CATEGORY_GUIDE = {
    "预算": (
        "钱从哪出、谁批、批到哪一步？"
        "有风险的样子：预算被明确拒绝、冻结、削减、跨年未批。"
        "以下都只是不确定，写 状态：无 + 确定性：uncertain，不要写成 出现："
        "“要量化效果才批预算”“审批路径已明确”“9 月锁预算”“预算在走流程但尚未获批”。"
        "判定口径：出现报价区间、批复、冻结、削减、跨年未批等具体预算动作，写 出现 + present；"
        "只提到“预算口径收紧/需要审批”但还没有预算动作时，写 无 + uncertain。"
        "未提预算、未确认额度/审批层级/上会时间也是信息缺口，写 无 + uncertain。"
    ),
    "决策链": (
        "能拍板的人见了吗？评审/采购/法务走到哪？"
        "有风险的样子：只接触执行岗、关键决策人未确认或回避、评审/采购/法务未排期、流程加了一道。"
        "不能算：把业务负责人支持当成决策已定。"
        "判定口径：先看 stakeholders 或 decision.* 字段是否已经出现；"
        "requirements.sponsor、support.internal 属于需求与内部支持，不算决策链信息。"
        "如果到当前帧还没出现，说明尚未进入决策链阶段，写 无 + absent，"
        "不要仅因为“还没见到决策人”就判 present。"
        "一旦这类信息出现，而最终决策人尚未直接确认、或评审/采购/法务任一未排期，"
        "就写 出现/存续 + present；知道决策人的角色名称不等于已确认。"
        "只有决策人已直接确认、且评审/采购/法务均已排期时，才写 无 + absent。"
    ),
    "竞争": (
        "客户还在看别家吗？"
        "有风险的样子：明确点名竞品、竞品进入 POC/试用/比价、客户提出自研、竞品低价+高层关系。"
        "判定口径：只有具体竞品事实才算风险；"
        "仅列出泛泛的厂商类别（如“数据中台厂商”“AI 应用厂商”）、"
        "或只是“了解竞品介入情况”这类拜访计划，都不算竞争风险，写 无 + absent。"
        "没听说竞品写 无 + absent；仅口头传闻、未经证实写 无 + uncertain；"
        "不能因为“没提到”就认定有竞争风险。"
    ),
    "时间进度": (
        "客户要的时间，条件来得及吗？"
        "有风险的样子：里程碑明确后移、关键会议连续取消、承诺日期已过未交付、"
        "客户明确压缩工期且有具体事实。"
        "不算风险：里程碑清单、周期估算、目标日期、验收节点、“年底前看到成果”等只是计划信息；"
        "不要自行做日期算术推断（如“4–5 个月与 12 月验收冲突”）。"
        "判定口径：必须有实际发生的改期、取消、推迟、延误或范围变化导致计划调整，"
        "才写 出现 + present；只有计划信息时写 无 + absent。"
        "只是尚未谈时间、未给日期、未排期，写 无 + absent。"
    ),
    "客户关系": (
        "关键人还在推吗？"
        "有风险的样子：关键人调岗/离职/被替换、关键人明确回避或不再参与、"
        "口头支持明确不落地（有后续反证）。"
        "不算风险：单纯的响应变慢、会议改期、尚未确认关键人、只接触执行岗；"
        "响应变慢属于过程信号，后两者属于决策链信息缺口，都写 无 + absent。"
        "关系风险必须由 attitudes 或 exec_* 类字段（关键人本身的变化）支撑；"
        "仅凭 contact.response（回复快慢）不能判 present。"
    ),
}

# DeepSeek 的默认接口地址和模型；.env 没填时使用。
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"

# --watch 模式轮询 features.jsonl 的默认间隔（秒）。

# 这些 HTTP 状态码通常是瞬时的，值得重试；401/403/400 等直接报错。
RETRY_HTTP_STATUS = {429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
MAX_RETRIES = 4                 # 首次请求 + 最多 4 次重试（含 Cloudflare 5xx）
REQUEST_TIMEOUT = 120           # 单次请求超时（秒）
TEMPERATURE = 0.0               # 温度 0：风险判定需要可复现，减少随机漂移
MAX_TOKENS = 2048               # 每次只输出一个区块，2048 足够

# ---------------------------------------------------------------------------
# System Prompt：人设、单类风险口径、输出格式、判断原则
# ---------------------------------------------------------------------------

def build_system_prompt() -> str:
    """构造所有风险类别共享的 system prompt，保证前缀缓存可跨类复用。"""
    return """你，融汇、客观、理性、专业的销售/采购经理，洞察人性和项目的客观实在。

【任务】
你会看到一个 B2B 商机从第 1 个 seq 到当前 seq 的全部拜访变化，以及此前每个 seq 对某一类风险的历史输出。
用户会在 prompt 末尾指定本次分析的风险类别；你只分析这一类风险，判断当前 seq 该类风险是否成立、处于生命周期的哪个状态，并输出风险内容。

技术验证失败、OCR/ASR、系统集成、架构、数据安全合规不属于五类业务风险；
它们只能作为事实背景，不能写成独立风险类别。

【输出格式】
只输出一个区块，严格使用下面的六行格式，区块内不要空行、不要输出其他区块：

类型：预算
状态：存续
确定性：present
等级：high
依据：seq 12「预算要推迟到下一季度」
缺口：预算额度 / 上会日期 / 审批人

（以上“预算”仅为格式示例，实际必须写本次分析类别。）

字段说明：
- 状态：只能取「出现 / 存续 / 转变 / 消除 / 无」之一，含义和转移规则见【状态定义】与【状态转移表】。
- 确定性：只能取 present / uncertain / absent 之一：
  * present：当前 seq 有具体不利事实，足以确认风险成立。
  * uncertain：有具体线索或疑点，但证据不足以确认风险成立；也可能只是关键信息缺口。
  * absent：没有风险迹象，或风险已经消除。
  * 合法组合：出现/存续/转变 -> present 或 uncertain；无 -> absent 或 uncertain；消除 -> absent。
  * 单纯的“未提及 / 未确认 / 未排期 / 未给日期”本身不是风险事实：预算、决策链可写 无 + uncertain；时间进度、客户关系写 无 + absent。
- 等级：low / medium / high / critical；状态为「无」时写 low。
- 依据：只能写原文引用，格式为 seq N「原文」，多条用“；”分隔；原文必须与 features 中 changes[].evidence、new_facts 或其他字段的文字完全一致，不得改写、拼接、概括；引用不到原文时写“无”。
  * 状态为出现/存续/转变且确定性为 present 时，依据必须至少包含一条可逐字核对的原文；否则应降为 uncertain 或 无。
- 缺口：还需要确认的信息，用“ / ”分隔；没有写“无”。
- 无论有没有风险，六行都必须写全；状态为「无」时也要完整写出确定性、等级、依据、缺口。
- 不要输出解释、前言、总结、Markdown 代码块、JSON 或其他风险类别；只输出这一个区块。

【状态定义】
- 出现：该种风险在此 seq 中出现；上一个 seq 的状态为「无」或「消除」（第 1 个 seq 之前视为「无」）。
- 存续：该种风险在此 seq 中依然延续；上一个 seq 的状态为「出现」「存续」或「转变」。
- 转变：该种风险在此 seq 中出现变化，但是依然存在（如风险点转移、等级升降、触发原因变化）；上一个 seq 的状态为「出现」「存续」或「转变」。
- 消除：该种风险在此 seq 中消除了；上一个 seq 的状态为「出现」「存续」或「转变」。
- 无：该种风险在此 seq 中没有出现；上一个 seq 的状态为「消除」，或此前已经是「无」（风险持续未出现）；第 1 个 seq 之前视为初始「无」。

【状态转移表】
行是上一个 seq 的状态，列是本 seq 可以写的状态（✓ 表示允许）：

| 上一状态 \\ 本状态 | 出现 | 存续 | 转变 | 消除 | 无 |
|---|---|---|---|---|---|
| 无（含第 1 个 seq 之前） | ✓ |  |  |  | ✓ |
| 消除 | ✓ |  |  |  | ✓ |
| 出现 |  | ✓ | ✓ | ✓ |  |
| 存续 |  | ✓ | ✓ | ✓ |  |
| 转变 |  | ✓ | ✓ | ✓ |  |

状态判定要求：
- 必须与此前最后一个 seq 的状态构成上表中的合法转移，不允许「出现」连续出现两次。
- 状态只表示风险在生命周期中的位置，不表示证据强弱；风险是否确认、证据是否充分写在“确定性”里。
- 出现/转变必须有当前 seq 的具体不利事实，依据必须至少包含一条当前 seq 的原文引用；只引用历史 seq 不能支撑出现/转变。
- 存续表示此前已确认的风险仍未解除，可以沿用此前的确认证据；但如果当前 seq 明确显示风险已解除，应写「消除」，不能机械存续。
- 单纯的“未提及/未确认/未排期/未给日期”不算风险出现，应写「无」（决策链的“关键决策人未确认”除外，它本身就是决策链风险）。
- 状态与确定性必须满足：出现/存续/转变 -> present 或 uncertain；无 -> absent 或 uncertain；消除 -> absent。
- 风险仍然存在、只是内容或程度变了，用「转变」，不要用「消除」；风险确实不存在了才用「消除」。
- 「消除」之后，后续 seq 仍没有该风险写「无」；风险重新出现时写「出现」，不要写「存续」或「转变」。

【判断原则】
1. 只依据给出的历史，不补充输入没有提供的事实。
2. 必须结合此前所有 seq 的变化，不要只看当前 seq；注意趋势、反复、前后矛盾和长期缺口。
3. 技术问题只能作为背景事实，不能写成风险，也不能扩展成新的风险类别。
4. 不要把客户热情当成预算已批；不要把业务负责人支持当成决策已定；不要因为提过竞品就认定竞争风险，也不要因为没听说就认为没有竞争；不要因为关系好就认为没有关系风险。
5. 区分“客户口头支持、技术认可、正式审批、已签约”等不同事实状态，不要把口头支持写成已确认。
6. 依据必须逐字引用原文，不要编造、改写或把多句话拼接成一句“引文”；引用不到原文就写“无”。
7. 此前的风险输出是历史判断，不是不可更改的结论；如果后续事实推翻了它，以当前 seq 的证据为准进行修正。
8. 本 seq 的状态必须符合【状态转移表】：先确认此前最后一个 seq 的状态，再判断本 seq 是延续（存续）、变化（转变）、消失（消除）、重新出现（出现），还是仍然没有（无）。
9. 当前 seq 的风险可以由更早的 seq 触发，依据可以引用更早的 seq，不要只盯当前这一行。
10. 信息缺口一般不是风险事实：没写预算、没写时间、没确认关系，不能因此断言风险已经出现；但决策链的“关键决策人未确认”是例外。
11. 出现/转变由本 seq 的新事实支撑；存续可以沿用此前的确认证据，但当前 seq 若明确解除风险，必须写消除。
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
# Prompt 构造：每次带上“全部历史 + 本线程此前的输出”
# ---------------------------------------------------------------------------

def build_messages(
    rows: list[dict],
    outputs: list[str],
    index: int,
    category: str,
    previous_state: str = "无",
) -> list[dict]:
    """构造第 index 个 seq、某一类风险的请求。

    rows[:index + 1] 是截至当前 seq 的全部快照；
    outputs 是该线程此前每个 seq 对这一类风险的输出（已带 seq 标题）；
    previous_state 是该线程上一个 seq 的最终状态（第 1 个 seq 为「无」）。
    """
    current = rows[index]
    case_id = current.get("case_id")
    seq = current.get("seq")
    date = current.get("date", "未知")
    stage = current.get("stage_after", "未知")

    # 原始 JSONL 一行一条，最忠实于数据，也方便模型看到全部字段。
    history = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows[: index + 1])
    prior_outputs = (
        "\n\n".join(outputs)
        if outputs
        else f"（无，当前是【{category}】风险的第 1 次判断）"
    )

    # 前缀缓存顺序：case_id + 历史快照必须放在最前面。
    # 当前 seq/日期/阶段等每帧变化的字段放到 history 之后，
    # 否则每个 seq 都会在开头打断 DeepSeek 的前缀缓存。
    user_prompt = f"""【商机】
case_id：{case_id}

【截至当前 seq 的全部拜访变化】
以下每行是一个 seq 的 JSON 快照，从第 1 个 seq 到当前 seq：
{history}

【当前 seq】
seq：{seq}
日期：{date}
阶段：{stage}

【本次分析类别】
{category}

【{category} 风险口径】
{CATEGORY_GUIDE[category]}

【此前各 seq 的{category}风险输出】
{prior_outputs}

【本 seq 的状态约束】
上一个 seq 的{category}状态：{previous_state}
本 seq 的状态必须按 system prompt 的【状态转移表】合法转移：
- 上一状态「无」或「消除」：只能写「无」或「出现」；
- 上一状态「出现」「存续」或「转变」：只能写「存续」「转变」或「消除」。
确定性必须与状态匹配：出现/存续/转变 -> present 或 uncertain；无 -> absent 或 uncertain；消除 -> absent。
出现/转变必须有当前 seq 的具体不利事实；只有“未提及/未确认/未排期”等信息缺口时写「无」（决策链除外）。
出现/转变的依据里必须至少有一条 seq {seq}（当前 seq）的原文引用；存续可以沿用此前的确认证据。

【本次任务】
请只针对当前 seq（seq {seq}）判断【{category}】风险，只输出一个区块。
输出的“类型：”必须写【{category}】；system prompt 示例里的“预算”只是格式示例。
必须基于上面的全部历史判断，不要只看当前这一条；不要机械重复此前 seq 的内容。
此前的输出只是历史判断；如果新事实改变了判断，以当前 seq 的证据为准。
依据只能逐字引用原文（seq N「原文」），引用不到就写“无”；不要改写或拼接引文。
严格按 system prompt 规定的六行格式输出，状态和确定性必须符合上面的约束，不要输出任何额外解释。"""

    return [
        {"role": "system", "content": build_system_prompt()},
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
            "User-Agent": "risk-agent/2.0",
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
    label: str = "",
) -> dict:
    """带重试的模型调用：只对瞬时错误重试，鉴权/参数错误立即失败。

    label 用于并发时区分是哪个风险线程打出的日志。
    """
    last_error = ""
    prefix = f"[{label}] " if label else ""

    for attempt in range(MAX_RETRIES + 1):
        try:
            result = post_chat(messages, api_key, base_url, model)
            if os.getenv("CACHE_STATS") == "1":
                usage = result.get("usage") or {}
                if "prompt_cache_hit_tokens" in usage or "prompt_cache_miss_tokens" in usage:
                    print(
                        f"    {prefix}[cache] hit={usage.get('prompt_cache_hit_tokens', '?')} "
                        f"miss={usage.get('prompt_cache_miss_tokens', '?')}",
                        file=sys.stderr,
                    )
            return result
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            last_error = f"HTTP {exc.code}：{detail[:800]}"
            if exc.code in RETRY_HTTP_STATUS and attempt < MAX_RETRIES:
                wait = 2 ** attempt
                print(f"    {prefix}[重试] {last_error}；{wait}s 后重试", file=sys.stderr)
                time.sleep(wait)
                continue
            if exc.code == 401:
                last_error += "（请检查 DEEPSEEK_API_KEY 是否正确）"
            if exc.code == 402:
                last_error = "账户余额不足（HTTP 402），请充值后重试"
                raise RuntimeError(f"DeepSeek 请求失败：{last_error}") from exc
            raise RuntimeError(f"DeepSeek 请求失败：{last_error}") from exc
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
            last_error = str(exc)
            if attempt < MAX_RETRIES:
                wait = 2 ** attempt
                print(f"    {prefix}[重试] {last_error}；{wait}s 后重试", file=sys.stderr)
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


def parse_fields(text: str) -> dict[str, str]:
    """把单区块输出解析成 {字段名: 值}（按行首匹配标签）。"""
    fields: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        for label in REQUIRED_LABELS:
            if line.startswith(label):
                fields[label[:-1]] = line[len(label):].strip()
                break
    return fields


QUOTE_RE = re.compile(r"seq\s*(\d+)\s*「(.*?)」")


def extract_quoted_evidence(text: str) -> list[tuple[int, str]]:
    """从“依据”里提取 seq N「原文」形式的引文。"""
    return [
        (int(match.group(1)), match.group(2).strip())
        for match in QUOTE_RE.finditer(text)
        if match.group(2).strip()
    ]


def collect_strings(value, out: list[str]) -> None:
    """递归收集 JSON 里的所有字符串值，用于逐字比对引文。"""
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            out.append(str(key))
            collect_strings(item, out)
    elif isinstance(value, list):
        for item in value:
            collect_strings(item, out)


def feature_corpus(rows: list[dict]) -> str:
    parts: list[str] = []
    for row in rows:
        collect_strings(row, parts)
    return "\n".join(parts)


def check_content(
    text: str,
    seq: object,
    category: str,
    previous_state: str = "无",
    rows: list[dict] | None = None,
    index: int | None = None,
) -> None:
    """轻量检查：只告警，不篡改模型输出。

    检查单类风险区块的字段、状态转移、状态与确定性的组合，
    以及“依据”里的引文能否在 features 原文中逐字找到。
    """
    if not text.strip().startswith("类型："):
        print(f"    [警告] seq {seq} [{category}]: 区块不是以“类型：”开头", file=sys.stderr)
    if text.count("类型：") > 1:
        print(f"    [警告] seq {seq} [{category}]: 输出了多个风险区块", file=sys.stderr)

    fields = parse_fields(text)
    missing = [label[:-1] for label in REQUIRED_LABELS if label[:-1] not in fields]
    if missing:
        print(
            f"    [警告] seq {seq} [{category}]: 缺少字段 {'、'.join(missing)}",
            file=sys.stderr,
        )

    type_value = fields.get("类型")
    if type_value and category not in type_value:
        print(
            f"    [警告] seq {seq}: 类型为 {type_value!r}，期望包含“{category}”",
            file=sys.stderr,
        )

    state = fields.get("状态")
    if state and state not in RISK_STATES:
        print(
            f"    [警告] seq {seq} [{category}]: 状态 {state!r} "
            f"不在 {'/'.join(RISK_STATES)} 中",
            file=sys.stderr,
        )
    elif state:
        allowed = STATE_TRANSITIONS.get(previous_state)
        if allowed is not None and state not in allowed:
            print(
                f"    [警告] seq {seq} [{category}]: 状态 {state!r} 不能从"
                f"上一状态 {previous_state!r} 转移（允许：{'/'.join(sorted(allowed))}）",
                file=sys.stderr,
            )

    certainty = fields.get("确定性")
    if certainty and certainty not in CERTAINTY_VALUES:
        print(
            f"    [警告] seq {seq} [{category}]: 确定性 {certainty!r} "
            f"不在 {'/'.join(CERTAINTY_VALUES)} 中",
            file=sys.stderr,
        )
    elif certainty and state in STATE_CERTAINTY:
        if certainty not in STATE_CERTAINTY[state]:
            print(
                f"    [警告] seq {seq} [{category}]: 状态 {state!r} 与"
                f"确定性 {certainty!r} 组合不合法（允许：{'/'.join(sorted(STATE_CERTAINTY[state]))}）",
                file=sys.stderr,
            )

    basis = fields.get("依据") or ""
    quotes = extract_quoted_evidence(basis)
    if not quotes:
        if state in ("出现", "存续", "转变") and certainty == "present":
            print(
                f"    [警告] seq {seq} [{category}]: 确定性为 present，但依据里没有"
                "可逐字核对的 seq N「原文」引用",
                file=sys.stderr,
            )
        return

    current_seq = (index + 1) if index is not None else int(seq)
    if state in ("出现", "转变") and not any(
        ev_seq == current_seq for ev_seq, _ in quotes
    ):
        print(
            f"    [警告] seq {seq} [{category}]: 状态为 {state}，但依据里没有当前 seq"
            f"（seq {current_seq}）的原文引用",
            file=sys.stderr,
        )

    if rows is None or index is None:
        return

    corpus = feature_corpus(rows[: index + 1])
    for ev_seq, quote in quotes:
        if ev_seq > current_seq:
            print(
                f"    [警告] seq {seq} [{category}]: 依据引用了未来的 seq {ev_seq}",
                file=sys.stderr,
            )
        if quote not in corpus:
            print(
                f"    [警告] seq {seq} [{category}]: 依据引文无法在 features 原文中找到："
                f"{quote[:40]!r}",
                file=sys.stderr,
            )


# ---------------------------------------------------------------------------
# 线程：每个风险一个工作线程；每个 seq 一个批次屏障
# ---------------------------------------------------------------------------







# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------



if __name__ == "__main__":
    raise SystemExit(main())
