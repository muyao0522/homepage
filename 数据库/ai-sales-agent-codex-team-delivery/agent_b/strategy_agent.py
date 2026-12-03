# -*- coding: utf-8 -*-
"""Agent B - 策略推演、反例检测、T4 情境变化分析与 PredictionStrategyReport 门禁"""
from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from agent_b.outcome_agent import (
    FORBIDDEN_CLAIMS,
    REQUIRED_CATS,
    schema_validator,
    predict_outcome,
    validate_risk_snapshot,
)

LEVEL_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
STATUS_RANK = {"absent": 0, "uncertain": 1, "present": 2}
CAT_ZH = {
    "budget": "预算",
    "decision_chain": "决策链",
    "competition": "竞争",
    "timeline": "时间进度",
    "relationship": "客户关系",
}

EIGHT_QUESTIONS = (
    "what_first",        # 1. 先解决什么
    "which_path",        # 2. 选哪条路（核心取舍）
    "preconditions",     # 3. 需要什么条件
    "expected_gain",     # 4. 能得到什么（可验证收益）
    "cost",              # 5. 要付出什么（时间/资源/关系/机会成本）
    "new_risks",         # 6. 可能引入什么新风险
    "validation_signal", # 7. 怎么知道有效（验证信号）
    "stop_loss",         # 8. 什么时候停（止损/退出条件）
)

FALLBACK_STRATEGIES = {
    "budget": [
        {
            "strategy_id": "A",
            "title": "路径 A：联合财务/采购锁死专项口径与上会时间",
            "target_role": "采购负责人 / 财务预算接口人",
            "action_1_2w": "未来 1 周内由业务接口人引荐，与采购及财务召开 30 分钟预算口径对齐会，明确归属专项、审批额度上限与上会日期。",
            "what_first": "优先解决预算归属与审批时间不明的问题，避免后期方案定稿却无钱立项。",
            "which_path": "走「财务/流程直通」路线，而非先靠技术演示拉高需求预期。",
            "preconditions": "现有业务接口人愿意协助约见采购或财务人员。",
            "expected_gain": "拿到明确的预算专项名称、金额上限及上会排期（书面或会议纪要确认）。",
            "cost": "需提前暴露报价区间，且存在被采购压价或要求公开招标的流程成本。",
            "new_risks": "若当前年度预算确实已用尽，可能当场触发项目延后至下一财年。",
            "validation_signal": "1 周内完成三方会议并拿到可核验的预算审批节点表。",
            "stop_loss": "若连续 2 周无法约到任何预算审批方且无明确上会时间，降级投入转为低频跟进。",
        },
        {
            "strategy_id": "B",
            "title": "路径 B：拆分为小额试点分期立项，先核实试点采购条件",
            "target_role": "业务部门负责人 / 研发团队负责人",
            "action_1_2w": "未来 2 周内向业务负责人提交分期报价方案（请采购确认允许独立试点后，一期聚焦一个可单独验收的场景），争取先签小额试点合同。",
            "what_first": "优先解决大额总预算审批周期过长或跨年冻结的卡点。",
            "which_path": "走「范围拆分 + 小步立项」路线，而非等待集团大额总预算一次性批复。",
            "preconditions": "核心产品支持按模块/场景拆期交付，且客户部门级有独立小额预算权限。",
            "expected_gain": "缩短审批链条至部门级，最快本月落地一期合同并建立在场优势。",
            "cost": "首期合同额缩小，且需投入额外售前人力做分期架构切分与 ROI 测算。",
            "new_risks": "一期若未做出量化效果，二期大额扩建仍可能被财务否决或被竞品切入。",
            "validation_signal": "2 周内业务负责人认可一期范围清单并启动部门内小额采购申请。",
            "stop_loss": "若客户明确要求必须整体一次性招标、拒绝分期立项，立即切换回路径 A。",
        },
    ],
    "decision_chain": [
        {
            "strategy_id": "A",
            "title": "路径 A：通过业务支持者向上约见最终拍板人（分管副总）",
            "target_role": "分管研发副总裁 / 最终审批人",
            "action_1_2w": "未来 1 周内准备 1 页业务价值与 ROI 摘要，请求部门负责人安排向分管副总做 15 分钟高层汇报。",
            "what_first": "优先打通最终拍板人，消除「执行层认可但高层不知情」的否决风险。",
            "which_path": "走「自上而下高层背书」路线，而非先逐个攻克采购/法务评审环节。",
            "preconditions": "部门负责人愿意背书并协助引荐更高层领导。",
            "expected_gain": "确认高层对项目的优先级态度、预算方向及核心关注点。",
            "cost": "消耗部门负责人内部信用，且我方需投入高管/资深架构师陪同汇报。",
            "new_risks": "若前期业务价值论证不够扎实，高层直接质疑可能导致项目当场叫停。",
            "validation_signal": "2 周内完成高层会面并获得明确的后续立项/评审指令。",
            "stop_loss": "若对方反复推脱无法安排高层沟通，说明内部推动力不足，转路径 B 或降级跟进。",
        },
        {
            "strategy_id": "B",
            "title": "路径 B：前置对接信息安全、法务与采购评审清单",
            "target_role": "信息安全负责人 / 采购与法务专员",
            "action_1_2w": "未来 2 周内主动索取客户数据不出域安全规范与采购准入清单，逐项出具书面合规应答与部署架构说明。",
            "what_first": "优先扫清具备「一票否决权」的合规与采购流程障碍。",
            "which_path": "走「横向扫雷 + 制度合规前置」路线，而非强行越级约见高层。",
            "preconditions": "客户愿意开放信息安全及采购评审标准文档。",
            "expected_gain": "提前锁定评审周期与准入红线，避免商务阶段被一票否决。",
            "cost": "需要投入安全架构与法务法审人力，短期内不会直接带来预算承诺。",
            "new_risks": "过早暴露合规细节可能拉长前期技术澄清周期。",
            "validation_signal": "2 周内拿到安全/采购部门的书面初审反馈与正式评审排期。",
            "stop_loss": "若发现存在硬性合规红线且我方产品短期无法满足，及时止损退出。",
        },
    ],
    "competition": [
        {
            "strategy_id": "A",
            "title": "路径 A：围绕客户核心痛点发起定量 POC 指标对标",
            "target_role": "技术评审组 / 研发工程师",
            "action_1_2w": "未来 2 周内向客户提出基于真实脱敏样本的 3 项核心准确率/耗时指标测试，并争取将我方优势指标写入选型评分表。",
            "what_first": "优先用可量化的技术实测差距压制低价竞品或开箱即用方案。",
            "which_path": "走「技术指标壁垒」路线，而非直接参与商务价格战。",
            "preconditions": "客户尚未锁定最终选型结果，且愿意提供脱敏测试数据。",
            "expected_gain": "形成书面 POC 测试报告，提高我方在技术评标环节的权重。",
            "cost": "投入 1-2 周研发/实施工程师支持 POC，存在资源沉没成本。",
            "new_risks": "若实测效果未显著领先竞品，反而会放大我方报价劣势。",
            "validation_signal": "客户技术团队书面签字认可 POC 指标并采纳为选型依据。",
            "stop_loss": "若客户拒绝提供测试环境或仅以最低价中标，立即停止重度 POC 投入。",
        },
        {
            "strategy_id": "B",
            "title": "路径 B：重构 TCO 总拥有成本与分项报价，化解低价竞争",
            "target_role": "采购部 / 业务部门负责人",
            "action_1_2w": "未来 1 周内将报价拆分为平台授权、实施集成与可选驻场三项，并提交 3 年总拥有成本（含运维与二次开发隐性成本）对比材料。",
            "what_first": "优先化解竞品低价策略对采购与决策层的吸引力。",
            "which_path": "走「商务结构重组 + 全周期价值对比」路线，而非继续加码技术测试。",
            "preconditions": "基本摸清竞品报价模式与客户预算敏感点。",
            "expected_gain": "在不直接大幅降价的前提下，让客户看到我方长期性价比优势。",
            "cost": "需要内部审批灵活的商务报价结构，可能压缩部分服务毛利。",
            "new_risks": "若竞品具备强集团高层关系，单纯商务对比仍难翻盘。",
            "validation_signal": "采购与业务方接受分项报价口径并邀请进入下一轮商务澄清。",
            "stop_loss": "若客户坚持要求无条件匹配竞品底价且跌破我方毛利红线，果断放弃。",
        },
    ],
    "timeline": [
        {
            "strategy_id": "A",
            "title": "路径 A：砍掉非核心需求，锁定 MVP 最小可用交付范围",
            "target_role": "业务负责人 / 研发工程师",
            "action_1_2w": "未来 1 周内梳理需求优先级清单，与客户协商将非核心场景移至二期，保住原定上线节点。",
            "what_first": "优先解决「范围不断扩大但交付死线不变」的进度失控风险。",
            "which_path": "走「保时间、控范围」路线，而非盲目承诺全量需求按期交付。",
            "preconditions": "客户最看重既定上线时间点，且对功能优先级存在可协商空间。",
            "expected_gain": "达成书面确认的一期 MVP 边界，降低项目延期与违约风险。",
            "cost": "需要投入沟通成本说服多部门妥协，一期合同范围可能收窄。",
            "new_risks": "若竞品承诺全量按期交付，可能引发客户横向对比不满。",
            "validation_signal": "1 周内双方签字确认缩减后的一期交付清单与里程碑。",
            "stop_loss": "若客户既不肯减范围也不肯延节点，升级风险预警避免接下必亏项目。",
        },
        {
            "strategy_id": "B",
            "title": "路径 B：倒排六环节审批甘特图，推动客户重设合理里程碑",
            "target_role": "项目牵头人 / 采购与安全接口人",
            "action_1_2w": "未来 1 周内将招标（6-8 周）、安全评审、用印等客观外部周期做成倒排计划表，提交客户共同重新对齐可行上线时间。",
            "what_first": "优先消除客户对内部审批与合规耗时的不切实际预期。",
            "which_path": "走「保范围、调节点」路线，而非强行删减业务场景。",
            "preconditions": "客户上线时间并非绝对刚性政策死线，可依据内部流程客观调整。",
            "expected_gain": "把不可控的审批耗时显性化，让客户内部共同承担节点推进责任。",
            "cost": "项目签约与回款周期相应后移，增加长周期内外部变数。",
            "new_risks": "周期拉长可能触发跨年预算冻结或关键人员变动。",
            "validation_signal": "客户认可倒排计划并明确各部门评审的责任人与完成日期。",
            "stop_loss": "若客户内部无人认领关键前置评审节点，判定为高停滞风险并缩减投入。",
        },
    ],
    "relationship": [
        {
            "strategy_id": "A",
            "title": "路径 A：快速重建新对接人信任，补齐项目背景交接",
            "target_role": "新任业务负责人 / 新对接人",
            "action_1_2w": "未来 1 周内整理一份 1 页历史进展与价值收益简报，主动约见新负责人做 30 分钟一对一对齐，了解其新任期 KPI 重点。",
            "what_first": "优先化解原关键人调岗/响应变慢导致的内部推动真空。",
            "which_path": "走「新关键人单点破冰」路线，而非仅靠邮件催促原对接人。",
            "preconditions": "已明确新任负责人的姓名与职责边界，且对方未明确拒绝沟通。",
            "expected_gain": "将新负责人的观望态度转化为明确诉求，重新建立常态化沟通节奏。",
            "cost": "部分前期已确认的需求可能需要按新负责人的视角重新调整。",
            "new_risks": "新负责人可能自带原有供应商偏好，导致重新选型。",
            "validation_signal": "2 周内成功完成 1 对 1 会面并约定下一次联合工作会议时间。",
            "stop_loss": "若连续 2 周约见被拒或以「忙」推脱，立即启动路径 B 寻找其他支点。",
        },
        {
            "strategy_id": "B",
            "title": "路径 B：多点建联（业务使用方 + 信息技术部），降低单点依赖",
            "target_role": "信息技术部牵头人 / 一线研发工程师团队",
            "action_1_2w": "未来 2 周内联合一线工程师与 IT 牵头人召开痛点复盘会，将一线使用诉求汇总成书面报告向上提交，倒逼项目重启。",
            "what_first": "优先打破单一对接人失联或口头支持不落地造成的停滞僵局。",
            "which_path": "走「多角色网状渗透」路线，而非把全部希望押在单一新负责人身上。",
            "preconditions": "前期已在研发工程师或 IT 部门建立了一定的技术认可基础。",
            "expected_gain": "形成多部门联合背书，即使单点人事变动项目仍能继续推进。",
            "cost": "横向协调多部门会议耗时较长，需投入额外售前支持资源。",
            "new_risks": "若绕过新任业务负责人过度推进，可能引起对方抵触情绪。",
            "validation_signal": "2 周内有至少 2 个不同部门的角色主动参与会议并推动下一步动作。",
            "stop_loss": "若多个部门均态度冷淡且无具体后续动作，判定商机停滞并转入长期培育池。",
        },
    ],
}


def select_primary_risk(risks: dict) -> tuple[str, dict[str, str]]:
    """锁定主风险（最高 status + level），其余风险标为 并行 / 监控 / 暂缓。"""
    def score(cat: str) -> tuple[int, int, int]:
        r = risks[cat]
        return (
            STATUS_RANK.get(r.get("status", "absent"), 0),
            LEVEL_RANK.get(r.get("level", "low"), 1),
            len(r.get("gaps") or []),
        )

    ranked = sorted(REQUIRED_CATS, key=score, reverse=True)
    primary = ranked[0]
    others = {}
    for cat in ranked[1:]:
        st = risks[cat].get("status", "absent")
        lv = risks[cat].get("level", "low")
        if st == "present" and lv in ("high", "critical"):
            others[cat] = "并行"
        elif st in ("present", "uncertain"):
            others[cat] = "监控"
        else:
            others[cat] = "暂缓"
    return primary, others


def check_strategy_distinctness(s1: dict, s2: dict) -> tuple[bool, str]:
    """反例检测：拦截换词版、同一策略加强版与缺少八问的策略。"""
    t1 = (s1.get("title", "") + s1.get("action_1_2w", "")).strip()
    t2 = (s2.get("title", "") + s2.get("action_1_2w", "")).strip()
    if not t1 or not t2:
        return False, "策略标题或行动内容为空"

    c1, c2 = set(t1), set(t2)
    jaccard = len(c1 & c2) / max(1, len(c1 | c2))
    if jaccard > 0.65:
        return False, f"两条策略表述高度雷同（Jaccard={jaccard:.2f}），疑似换词或同一策略加强版"

    for idx, s in enumerate((s1, s2), 1):
        for q in EIGHT_QUESTIONS:
            if not str(s.get(q, "")).strip():
                return False, f"策略 {idx} 缺少八问必填项: {q}"

    if s1.get("target_role", "").strip() == s2.get("target_role", "").strip() and s1.get("which_path", "").strip() == s2.get("which_path", "").strip():
        return False, "两条策略的目标对象与推进路径完全相同"

    if {s1.get("strategy_id"), s2.get("strategy_id")} != {"A", "B"}:
        return False, "策略编号必须分别为 A 和 B"
    return True, "通过实质不同检测"


def fact_guard_report(risks: dict, report: dict) -> list[str]:
    """FactGuard 全报告扫描：检查已配置的禁用断言。"""
    violations = []
    # 扫描生成的建议，原始证据作为引用保留。
    blob = json.dumps(report.get("strategies", []), ensure_ascii=False)
    for cat, bad_phrases in FORBIDDEN_CLAIMS.items():
        for p in bad_phrases:
            if p in blob:
                violations.append(f"[{CAT_ZH[cat]}] 策略包含需核验的断言: {p}")
    return violations


def _call_llm_strategies(risk_snapshot: dict, primary_cat: str, outcome_res: dict) -> list[dict] | None:
    """调用国产大模型基于真实 evidence 和 gaps 定制双路径八问策略（失败或反例检测不通过时返回 None）。"""
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key or os.getenv("STRATEGY_USE_LLM", "1") == "0":
        return None
    base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("LLM_MODEL", "deepseek-flash").strip()

    system_prompt = (
        "你是 B2B 销售策略顾问。针对给定的主风险，生成两条「实质不同」的未来 1-2 周可执行行动策略"
        "（不得是换词或同一策略的加强版，必须在不同切入对象、推进路径或成本收益上有真实取舍）。\n"
        "严禁编造 RiskSnapshot 中不存在的事实（如预算风险非 absent 时严禁声称预算已批）。\n"
        "严格输出 JSON 数组，包含 2 个对象，每个对象必须包含字段：\n"
        'strategy_id ("A"/"B"), title, target_role, action_1_2w, what_first, which_path, '
        "preconditions, expected_gain, cost, new_risks, validation_signal, stop_loss"
    )
    user_payload = {
        "stage": (risk_snapshot.get("context") or {}).get("stage"),
        "pred_outcome": outcome_res["pred_outcome"],
        "primary_risk_category": primary_cat,
        "primary_risk_detail": risk_snapshot["risks"][primary_cat],
    }
    body = json.dumps({
        "model": model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "Connection": "close"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`").lstrip("json").strip()
        arr = json.loads(content)
        if isinstance(arr, list) and len(arr) == 2:
            ok, _ = check_strategy_distinctness(arr[0], arr[1])
            if ok and REPORT_SCHEMA.evolve(schema=REPORT_SCHEMA.schema["properties"]["strategies"]).is_valid(arr):
                return arr
    except Exception:
        return None
    return None


REPORT_SCHEMA = schema_validator("prediction_strategy.schema.json")


def validate_prediction_strategy_report(report: dict) -> None:
    """PredictionStrategyReport 出口 JSON Schema 门禁。"""
    REPORT_SCHEMA.validate(report)
    if len(report["strategies"]) != 2:
        raise ValueError("必须输出恰好 2 条实质不同的策略")
    ok, msg = check_strategy_distinctness(report["strategies"][0], report["strategies"][1])
    if not ok:
        raise ValueError(f"反例检测未通过: {msg}")
    if report["fact_guard"]["violations"]:
        raise ValueError(f"FactGuard 拦截到重大事实虚构: {report['fact_guard']['violations']}")


def generate_prediction_strategy_report(risk_snapshot: dict) -> dict:
    """Agent B 完整入口：只读 RiskSnapshot，输出结局预测 + 双路径八问策略报告。"""
    validate_risk_snapshot(risk_snapshot)
    outcome_res = predict_outcome(risk_snapshot)
    risks = risk_snapshot["risks"]
    primary_cat, other_disp = select_primary_risk(risks)

    strategies = _call_llm_strategies(risk_snapshot, primary_cat, outcome_res)
    strategy_source = "llm"
    if not strategies:
        strategies = copy.deepcopy(FALLBACK_STRATEGIES[primary_cat])
        strategy_source = "template_fallback"

    if fact_guard_report(risks, {"outcome": outcome_res, "strategies": strategies}):
        strategies = copy.deepcopy(FALLBACK_STRATEGIES[primary_cat])
        strategy_source = "template_after_fact_guard"

    ok, check_msg = check_strategy_distinctness(strategies[0], strategies[1])
    report = {
        "case_id": risk_snapshot["case_id"],
        "seq": int(risk_snapshot["seq"]),
        "stage": (risk_snapshot.get("context") or {}).get("stage", ""),
        "outcome": outcome_res,
        "primary_risk": {
            "category": primary_cat,
            "category_zh": CAT_ZH[primary_cat],
            "status": risks[primary_cat].get("status"),
            "level": risks[primary_cat].get("level"),
            "evidence": risks[primary_cat].get("evidence", []),
            "gaps": risks[primary_cat].get("gaps", []),
        },
        "other_risks_disposition": {CAT_ZH[k]: v for k, v in other_disp.items()},
        "strategies": strategies,
        "strategy_source": strategy_source,
        "anti_pattern_check": {"passed": ok, "message": check_msg},
        "fact_guard": {"passed": True, "violations": []},
    }
    violations = fact_guard_report(risks, report)
    report["fact_guard"] = {"passed": len(violations) == 0, "violations": violations}
    validate_prediction_strategy_report(report)
    return report


def compare_scenarios(before_snapshot: dict, after_snapshot: dict) -> dict:
    """T4 情境变化分析：对比条件修改前后的风险变化、结局变化与未变风险保留情况。"""
    if before_snapshot["case_id"] != after_snapshot["case_id"]:
        raise ValueError("情境对照必须属于同一商机")
    r_before = generate_prediction_strategy_report(before_snapshot)
    r_after = generate_prediction_strategy_report(after_snapshot)

    changed_risks, unchanged_risks = [], []
    for cat in REQUIRED_CATS:
        b = before_snapshot["risks"][cat]
        a = after_snapshot["risks"][cat]
        if b != a:
            changed_risks.append({
                "category": CAT_ZH[cat],
                "changed_fields": sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)),
                "before": f"{b.get('status')}/{b.get('level')}",
                "after": f"{a.get('status')}/{a.get('level')}",
            })
        elif a.get("status") != "absent":
            unchanged_risks.append({
                "category": CAT_ZH[cat],
                "status_level": f"{a.get('status')}/{a.get('level')}",
            })

    return {
        "case_id": after_snapshot["case_id"],
        "seq": after_snapshot["seq"],
        "outcome_before": r_before["outcome"]["pred_outcome"],
        "outcome_after": r_after["outcome"]["pred_outcome"],
        "prob_win_before": r_before["outcome"]["prob_win"],
        "prob_win_after": r_after["outcome"]["prob_win"],
        "primary_risk_before": r_before["primary_risk"]["category_zh"],
        "primary_risk_after": r_after["primary_risk"]["category_zh"],
        "changed_risks": changed_risks,
        "retained_unchanged_risks": unchanged_risks,
        "strategy_switched": r_before["strategies"] != r_after["strategies"],
    }


if __name__ == "__main__":
    from evaluate import load_truth

    risk_truth, _, features = load_truth(Path("01_训练集"))
    key = ("case_02", 57)
    snap_before = {
        "case_id": "case_02",
        "seq": 57,
        "context": {"stage": features[key].get("stage_after"), "cadence": features[key].get("cadence", {})},
        "risks": risk_truth[key],
    }
    rep = generate_prediction_strategy_report(snap_before)
    print("=== 正常生成测试 (case_02 seq=57) ===")
    print("结局:", rep["outcome"]["pred_outcome"], "prob_win:", rep["outcome"]["prob_win"], "| 来源:", rep["strategy_source"])
    print("主风险:", rep["primary_risk"]["category_zh"], "| 其余风险处置:", rep["other_risks_disposition"])
    print("策略A:", rep["strategies"][0]["title"])
    print("策略B:", rep["strategies"][1]["title"])
    print("反例检测:", rep["anti_pattern_check"], "| FactGuard:", rep["fact_guard"])

    snap_after = copy.deepcopy(snap_before)
    snap_after["risks"]["budget"]["status"] = "absent"
    snap_after["risks"]["budget"]["level"] = "low"
    diff = compare_scenarios(snap_before, snap_after)
    print("\n=== T4 情境变化测试（预算获批） ===")
    print(json.dumps(diff, ensure_ascii=False, indent=2))