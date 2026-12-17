# -*- coding: utf-8 -*-
"""Strategy archetype library (5 categories x 3 archetypes).

Each archetype is an intervention logic, not a sentence template.  The template
generator fills the actions with the main risk's gaps and the current stage;
the LLM layer (later) may rewrite the language but must not change the
archetype.
"""
from __future__ import annotations

ARCHETYPES: dict[str, dict] = {
    # ------------------------------------------------------------------ budget
    "information_route": {
        "id": "information_route",
        "category": "budget",
        "name": "确认预算归属与上会路径",
        "logic": "先确认钱从哪出、谁批、批到哪一步",
        "target_roles": ["发起人", "预算/财务负责人", "销售负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "客户发起人 + 预算/财务负责人",
                "what": "确认预算归属、额度上限、上会时间与审批层级（重点：{gaps}）",
                "output": "书面预算路径确认",
            },
            {
                "when": "再下一次拜访",
                "who": "销售 + 方案负责人",
                "what": "按确认的额度与审批路径调整报价结构",
                "output": "匹配预算的报价版本",
            },
        ],
        "prerequisites": ["发起人愿意引荐", "客户允许财务口径沟通"],
        "benefits": ["最早排除预算硬约束", "避免在错误方案上投入"],
        "costs": ["可能暴露价格底线", "协调 1–2 周"],
        "new_risks": ["过早谈价可能引发比价"],
        "verification": "拿到预算归属、额度与上会日期的书面确认",
        "stop_condition": "对方拒绝披露预算口径时，转为方案适配路线",
        "suitability": "预算不确定但客户有明确发起人",
    },
    "solution_fit": {
        "id": "solution_fit",
        "category": "budget",
        "name": "用分期/缩范围匹配预算",
        "logic": "用方案结构匹配客户现有预算，而不是等新增预算",
        "target_roles": ["销售负责人", "交付负责人", "客户项目经理"],
        "actions": [
            {
                "when": "未来 1–2 周",
                "who": "销售 + 交付负责人",
                "what": "设计首期缩范围或按里程碑付款的两档方案",
                "output": "两档预算匹配方案",
            },
            {
                "when": "下一次拜访",
                "who": "销售 + 客户项目经理",
                "what": "确认首期范围、验收标准与付款节点",
                "output": "首期范围确认",
            },
        ],
        "prerequisites": ["客户接受分期或缩范围"],
        "benefits": ["不依赖新增预算即可启动", "降低客户决策门槛"],
        "costs": ["首期收入变小", "交付节奏变复杂"],
        "new_risks": ["范围缩水可能影响验收价值", "二期扩展不确定"],
        "verification": "客户确认首期范围和付款节点",
        "stop_condition": "客户坚持一次性全范围时，回到信息路线",
        "suitability": "预算已定但额度不足，或客户希望先小规模启动",
    },
    "internal_sponsor": {
        "id": "internal_sponsor",
        "category": "budget",
        "name": "借内部赞助者争取专项预算",
        "logic": "通过客户内部赞助者重新立项或争取专项预算",
        "target_roles": ["发起人", "内部赞助者", "客户高层"],
        "actions": [
            {
                "when": "下周内",
                "who": "客户发起人/内部赞助者 + 我方销售负责人",
                "what": "确认专项预算或重新立项路径（重点：{gaps}）",
                "output": "立项路径与关键节点",
            },
            {
                "when": "未来 1–2 周",
                "who": "销售 + 方案负责人",
                "what": "准备一页 ROI/业务价值材料",
                "output": "高层汇报材料",
            },
            {
                "when": "下一次汇报",
                "who": "我方高层 + 客户高层",
                "what": "汇报项目价值并争取预算优先级",
                "output": "高层支持意见",
            },
        ],
        "prerequisites": ["存在内部赞助者", "项目符合客户年度重点"],
        "benefits": ["可能拿到新增预算", "提升项目优先级"],
        "costs": ["周期长", "消耗高层关系"],
        "new_risks": ["过度承诺", "立项失败影响信任"],
        "verification": "取得立项/专项批复或预算会议排期",
        "stop_condition": "无赞助者或预算窗口关闭时，转为方案适配",
        "suitability": "预算不确定但项目战略价值高、有内部推动者",
    },
    # --------------------------------------------------------- decision_chain
    "lateral_alignment": {
        "id": "lateral_alignment",
        "category": "decision_chain",
        "name": "组织多角色联合澄清会",
        "logic": "把使用方、采购、财务、法务拉到一张桌上对齐",
        "target_roles": ["使用方负责人", "采购", "财务", "法务"],
        "actions": [
            {
                "when": "下周内",
                "who": "客户使用方负责人 + 我方销售",
                "what": "发起联合需求/评审澄清会，邀请采购、财务、法务",
                "output": "会议邀请与议程",
            },
            {
                "when": "会议当天",
                "who": "双方参会角色",
                "what": "确认评估标准、审批节点、各方关注点",
                "output": "会议纪要",
            },
            {
                "when": "会后一周",
                "who": "销售 + 客户项目经理",
                "what": "按纪要补齐缺失材料并确认下一步分工",
                "output": "行动清单",
            },
        ],
        "prerequisites": ["使用方愿意牵头", "各方时间可协调"],
        "benefits": ["一次打通多角色", "减少决策盲区"],
        "costs": ["协调成本高", "可能暴露内部异议"],
        "new_risks": ["会上出现新的否决点", "采购提前压价"],
        "verification": "会议纪要确认审批路径和各方分工",
        "stop_condition": "关键方拒绝参加时，转为自上而下路线",
        "suitability": "多部门各自为政、决策链不清晰",
    },
    "top_down": {
        "id": "top_down",
        "category": "decision_chain",
        "name": "先争取拍板人方向性支持",
        "logic": "先见拍板人拿方向，再倒推评审与采购流程",
        "target_roles": ["拍板人/分管领导", "指定对接人", "销售负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "我方销售负责人 + 客户拍板人/分管领导",
                "what": "汇报项目方向与业务价值，争取方向性支持",
                "output": "汇报纪要与支持意见",
            },
            {
                "when": "汇报后",
                "who": "客户拍板人指定对接人 + 我方销售",
                "what": "确认对接人与审批路径",
                "output": "对接人与审批路径确认",
            },
            {
                "when": "未来 1–2 周",
                "who": "销售 + 方案负责人",
                "what": "按指定路径倒推评审/采购材料",
                "output": "评审/采购材料清单",
            },
        ],
        "prerequisites": ["能接触到拍板人", "有高层引荐或既有关系"],
        "benefits": ["快速定方向", "减少下层反复"],
        "costs": ["消耗高层关系", "准备材料成本"],
        "new_risks": ["高层支持但下层不执行", "被要求提前承诺"],
        "verification": "拍板人明确指示并指定对接人",
        "stop_condition": "无法接触拍板人时，转为角色地图路线",
        "suitability": "下层推不动、需要高层定调",
    },
    "path_mapping": {
        "id": "path_mapping",
        "category": "decision_chain",
        "name": "补齐决策角色地图与审批节点",
        "logic": "先画清谁评估、谁推荐、谁审批、谁能否决",
        "target_roles": ["客户项目经理", "使用方", "采购", "财务", "法务"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 客户项目经理",
                "what": "列出使用、支持、采购、财务、法务、拍板角色",
                "output": "决策角色地图",
            },
            {
                "when": "未来 1–2 周",
                "who": "销售",
                "what": "逐个确认角色关注点与审批节点",
                "output": "角色关注点清单",
            },
            {
                "when": "下一次拜访",
                "who": "销售 + 客户项目经理",
                "what": "找出缺失角色和否决点，安排补位拜访",
                "output": "补位拜访计划",
            },
        ],
        "prerequisites": ["客户愿意提供组织与流程信息"],
        "benefits": ["低风险、系统性", "适合项目早期"],
        "costs": ["时间成本", "信息可能不全"],
        "new_risks": ["角色地图过期", "遗漏隐性决策人"],
        "verification": "角色地图经客户确认，关键角色都已接触",
        "stop_condition": "发现关键否决人无法接触时，转为自上而下路线",
        "suitability": "决策链不确定、项目早期",
    },
    # ------------------------------------------------------------- competition
    "value_proof": {
        "id": "value_proof",
        "category": "competition",
        "name": "用同口径 POC 建立技术证据",
        "logic": "用可比较的测试结果建立技术差异",
        "target_roles": ["技术负责人", "售前", "采购"],
        "actions": [
            {
                "when": "未来 1–2 周",
                "who": "客户技术负责人 + 我方售前",
                "what": "设计同口径 POC/对比测试方案",
                "output": "POC 方案",
            },
            {
                "when": "测试前",
                "who": "双方技术负责人",
                "what": "确认评估指标、数据范围和验收标准",
                "output": "测试指标确认",
            },
            {
                "when": "测试后",
                "who": "售前 + 客户技术负责人",
                "what": "输出量化对比报告，突出差异",
                "output": "对比测试报告",
            },
        ],
        "prerequisites": ["客户愿意投入测试资源", "有可比数据和场景"],
        "benefits": ["建立技术证据", "降低客户选择风险"],
        "costs": ["测试周期", "资源投入"],
        "new_risks": ["测试结果不利", "竞品跟进"],
        "verification": "客户认可测试方案或结果，进入短名单",
        "stop_condition": "客户不愿测试时，转为商务对冲路线",
        "suitability": "竞品已介入、技术差异可量化",
    },
    "commercial_hedge": {
        "id": "commercial_hedge",
        "category": "competition",
        "name": "用试点/分期降低决策门槛",
        "logic": "用商务结构降低客户选择风险",
        "target_roles": ["采购", "财务", "客户项目经理"],
        "actions": [
            {
                "when": "未来 1–2 周",
                "who": "销售 + 商务",
                "what": "设计试点转正式、分期或按效果付费方案",
                "output": "商务方案",
            },
            {
                "when": "下一次拜访",
                "who": "销售 + 客户采购",
                "what": "确认试点范围、成功标准和转正式条件",
                "output": "试点协议要点",
            },
            {
                "when": "试点结束",
                "who": "销售 + 客户项目经理",
                "what": "复盘试点结果并推进转正式",
                "output": "转正式决策材料",
            },
        ],
        "prerequisites": ["客户接受试点或分期", "内部可支持首期投入"],
        "benefits": ["降低客户决策门槛", "快速锁定试点"],
        "costs": ["首期收入/利润下降", "交付复杂"],
        "new_risks": ["试点失败", "价格体系被锚定"],
        "verification": "客户签署试点协议并明确转正式条件",
        "stop_condition": "客户要求无限期免费试用时停止",
        "suitability": "竞争激烈、客户价格敏感",
    },
    "standard_binding": {
        "id": "standard_binding",
        "category": "competition",
        "name": "参与选型标准，提高切换成本",
        "logic": "参与客户标准制定，把关键能力写成准入指标",
        "target_roles": ["技术负责人", "采购", "售前"],
        "actions": [
            {
                "when": "未来 1–2 周",
                "who": "售前 + 客户技术负责人",
                "what": "参与客户选型/验收标准讨论",
                "output": "标准讨论纪要",
            },
            {
                "when": "标准制定中",
                "who": "售前 + 销售",
                "what": "把关键能力写成准入指标",
                "output": "准入指标清单",
            },
            {
                "when": "下一次拜访",
                "who": "销售 + 客户项目经理",
                "what": "提供参考案例与集成方案，说明切换成本",
                "output": "参考案例与集成说明",
            },
        ],
        "prerequisites": ["客户愿意让厂商参与标准讨论", "有可验证的成功案例"],
        "benefits": ["建立结构性优势", "提高竞品进入门槛"],
        "costs": ["前期投入", "可能被视为绑定"],
        "new_risks": ["标准被竞品反向利用", "合规风险"],
        "verification": "选型标准包含我方优势指标，进入参考名单",
        "stop_condition": "客户坚持完全中立标准时，转为价值证明",
        "suitability": "早期选型、技术路线未定",
    },
    # ---------------------------------------------------------------- timeline
    "scope_for_time": {
        "id": "scope_for_time",
        "category": "timeline",
        "name": "拆首期范围保节点",
        "logic": "用范围换时间，先保首期可验收",
        "target_roles": ["客户项目经理", "交付负责人", "采购"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 交付负责人",
                "what": "拆首期/二期，锁定首期最小可验收范围",
                "output": "首期范围清单",
            },
            {
                "when": "未来 1–2 周",
                "who": "销售 + 客户项目经理",
                "what": "确认首期节点和验收标准",
                "output": "首期计划",
            },
            {
                "when": "项目启动前",
                "who": "销售 + 交付负责人",
                "what": "把二期写入路线图，不承诺具体日期",
                "output": "分期路线图",
            },
        ],
        "prerequisites": ["客户接受分期", "首期范围可独立验收"],
        "benefits": ["保住关键节点", "降低交付风险"],
        "costs": ["首期价值变小", "二期不确定"],
        "new_risks": ["客户认为范围缩水", "二期预算/优先级变化"],
        "verification": "客户确认首期范围和节点",
        "stop_condition": "客户坚持全范围时，转为期望管理",
        "suitability": "时间紧、范围大",
    },
    "process_parallel": {
        "id": "process_parallel",
        "category": "timeline",
        "name": "推动审批并行，压缩关键路径",
        "logic": "识别关键路径，推动预审和并行审批",
        "target_roles": ["客户项目经理", "采购", "法务", "交付负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 客户项目经理",
                "what": "梳理审批、采购、法务、安全的关键路径",
                "output": "关键路径图",
            },
            {
                "when": "未来 1–2 周",
                "who": "客户项目经理 + 我方交付",
                "what": "推动预审、并行审批、提前准备材料",
                "output": "并行审批计划",
            },
            {
                "when": "每周",
                "who": "销售 + 客户项目经理",
                "what": "设定每周节奏和升级机制",
                "output": "周节奏与升级机制",
            },
        ],
        "prerequisites": ["客户内部有人协调", "流程允许并行"],
        "benefits": ["压缩周期", "提前暴露卡点"],
        "costs": ["协调成本", "客户内部阻力"],
        "new_risks": ["流程违规", "审批返工"],
        "verification": "关键路径缩短或审批节点提前",
        "stop_condition": "客户流程不允许并行时，转为范围换时间",
        "suitability": "节点紧、流程长",
    },
    "expectation_management": {
        "id": "expectation_management",
        "category": "timeline",
        "name": "重排里程碑，管理预期",
        "logic": "把不现实的节点重新谈成可执行计划",
        "target_roles": ["客户项目经理", "拍板人", "交付负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 客户项目经理",
                "what": "重排里程碑，明确前置条件",
                "output": "新里程碑计划",
            },
            {
                "when": "未来 1–2 周",
                "who": "销售 + 客户项目经理",
                "what": "把外部依赖写成假设/风险清单",
                "output": "依赖与风险清单",
            },
            {
                "when": "每两周",
                "who": "双方项目组",
                "what": "做阶段性复盘并调整计划",
                "output": "复盘纪要",
            },
        ],
        "prerequisites": ["客户愿意重排", "有决策人参与"],
        "benefits": ["降低违约风险", "保持信任"],
        "costs": ["可能失去紧迫感", "项目延期"],
        "new_risks": ["客户转向竞品", "内部优先级下降"],
        "verification": "双方确认新里程碑和前置条件",
        "stop_condition": "客户不接受延期时，回到范围换时间",
        "suitability": "时间目标不现实、外部依赖多",
    },
    # ------------------------------------------------------------ relationship
    "relationship_rebuild": {
        "id": "relationship_rebuild",
        "category": "relationship",
        "name": "重建新关键人关系",
        "logic": "重新建立与新关键人的信任和推动力",
        "target_roles": ["新关键人", "销售负责人", "方案负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 客户新关键人",
                "what": "确认新关键人/决策人及其关注点",
                "output": "关键人画像",
            },
            {
                "when": "未来 1–2 周",
                "who": "我方销售负责人 + 客户新关键人",
                "what": "安排高层或负责人拜访",
                "output": "拜访纪要",
            },
            {
                "when": "下一次拜访",
                "who": "销售 + 方案负责人",
                "what": "重新做需求/价值对齐",
                "output": "需求对齐纪要",
            },
        ],
        "prerequisites": ["能接触新关键人", "有时间窗口"],
        "benefits": ["恢复推动力", "避免项目失联"],
        "costs": ["时间/关系投入", "可能需要重做需求"],
        "new_risks": ["新关键人有不同优先级", "旧关系失效"],
        "verification": "新关键人明确下一步并安排后续会议",
        "stop_condition": "新关键人明确不支持时，转为内部引荐或自上而下",
        "suitability": "关键人调岗、关系断档",
    },
    "internal_referral": {
        "id": "internal_referral",
        "category": "relationship",
        "name": "借原关键人引荐新负责人",
        "logic": "用原关键人/赞助者的信任网络建立多线联系",
        "target_roles": ["原关键人", "内部赞助者", "新负责人"],
        "actions": [
            {
                "when": "下周内",
                "who": "销售 + 原关键人/赞助者",
                "what": "了解新负责人背景和关注点",
                "output": "新负责人画像",
            },
            {
                "when": "未来 1–2 周",
                "who": "原关键人 + 新负责人 + 我方销售",
                "what": "请原关键人引荐并背书",
                "output": "引荐会纪要",
            },
            {
                "when": "引荐后",
                "who": "销售",
                "what": "用原网络建立多线联系",
                "output": "多线联系人清单",
            },
        ],
        "prerequisites": ["原关键人愿意帮忙", "原关键人仍有影响力"],
        "benefits": ["低成本、高信任", "快速恢复关系"],
        "costs": ["消耗原关系", "可能被拒绝"],
        "new_risks": ["原关键人已失势", "引荐不到位"],
        "verification": "完成引荐会，新关键人愿意继续沟通",
        "stop_condition": "原关键人无影响力时，转为关系重建",
        "suitability": "有内部赞助者、原关系仍在",
    },
    "low_cost_maintain": {
        "id": "low_cost_maintain",
        "category": "relationship",
        "name": "低成本维持存在，等待窗口",
        "logic": "用低投入保持接触，等待预算/组织窗口",
        "target_roles": ["销售", "售前", "客户项目经理"],
        "actions": [
            {
                "when": "每两周",
                "who": "销售",
                "what": "发送有价值材料或培训邀请",
                "output": "触达记录",
            },
            {
                "when": "未来 1 个月",
                "who": "售前 + 客户技术负责人",
                "what": "安排低风险试点或工作坊",
                "output": "试点/工作坊方案",
            },
            {
                "when": "每月",
                "who": "销售 + 客户项目经理",
                "what": "复盘项目窗口和优先级",
                "output": "复盘纪要",
            },
        ],
        "prerequisites": ["客户仍愿意保持接触", "项目未正式取消"],
        "benefits": ["低成本保持存在", "等待时机"],
        "costs": ["周期长", "可能被遗忘"],
        "new_risks": ["竞品趁机进入", "项目彻底冷却"],
        "verification": "客户持续回应并出现新的需求信号",
        "stop_condition": "连续两次无响应时，升级为关系重建",
        "suitability": "项目暂停/预算冻结、短期无决策窗口",
    },
}

ARCHETYPE_METRICS: dict[str, dict] = {
    "information_route": {
        "benefit_metrics": ["预算路径书面确认", "上会日期与审批层级明确"],
        "cost_breakdown": {
            "time": "协调 1–2 周",
            "resource": "销售 + 方案负责人参与",
            "relationship": "可能消耗发起人引荐额度",
            "opportunity_cost": "同期少做一轮方案演示",
        },
    },
    "solution_fit": {
        "benefit_metrics": ["首期范围与付款节点确认", "不依赖新增预算即可启动"],
        "cost_breakdown": {
            "time": "方案设计 1–2 周",
            "resource": "交付负责人投入",
            "relationship": "需要客户接受缩范围",
            "opportunity_cost": "首期收入变小，二期不确定",
        },
    },
    "internal_sponsor": {
        "benefit_metrics": ["立项/专项路径明确", "取得高层支持意见"],
        "cost_breakdown": {
            "time": "立项周期通常 2–4 周",
            "resource": "高层汇报材料与时间",
            "relationship": "消耗高层关系",
            "opportunity_cost": "可能错过本季度采购窗口",
        },
    },
    "lateral_alignment": {
        "benefit_metrics": ["审批路径会议纪要", "各方关注点清单"],
        "cost_breakdown": {
            "time": "协调会议约 1 周",
            "resource": "销售 + 客户项目经理",
            "relationship": "可能暴露内部异议",
            "opportunity_cost": "同期减少单点拜访",
        },
    },
    "top_down": {
        "benefit_metrics": ["拍板人方向性意见", "指定对接人"],
        "cost_breakdown": {
            "time": "汇报排期 1–2 周",
            "resource": "我方高层时间",
            "relationship": "消耗高层关系",
            "opportunity_cost": "若方向不支持，前期投入沉没",
        },
    },
    "path_mapping": {
        "benefit_metrics": ["角色地图与审批节点确认", "关键否决人识别"],
        "cost_breakdown": {
            "time": "1–2 周逐个确认",
            "resource": "销售时间",
            "relationship": "关系消耗低",
            "opportunity_cost": "推进速度相对较慢",
        },
    },
    "value_proof": {
        "benefit_metrics": ["同口径测试结果", "客户认可评估指标"],
        "cost_breakdown": {
            "time": "POC 2–4 周",
            "resource": "售前/测试资源",
            "relationship": "技术负责人投入",
            "opportunity_cost": "测试期间竞品可能先锁定",
        },
    },
    "commercial_hedge": {
        "benefit_metrics": ["试点协议签署", "转正式条件明确"],
        "cost_breakdown": {
            "time": "试点周期 2–4 周",
            "resource": "交付与商务投入",
            "relationship": "采购关系维护",
            "opportunity_cost": "首期利润下降",
        },
    },
    "standard_binding": {
        "benefit_metrics": ["准入指标写入选型标准", "参考案例进入名单"],
        "cost_breakdown": {
            "time": "标准讨论 2–4 周",
            "resource": "售前 + 销售",
            "relationship": "技术负责人支持",
            "opportunity_cost": "标准制定周期长",
        },
    },
    "scope_for_time": {
        "benefit_metrics": ["首期范围与节点确认", "二期路线图"],
        "cost_breakdown": {
            "time": "范围拆分约 1 周",
            "resource": "交付负责人",
            "relationship": "客户可能认为缩水",
            "opportunity_cost": "首期价值变小",
        },
    },
    "process_parallel": {
        "benefit_metrics": ["关键路径图", "审批节点提前"],
        "cost_breakdown": {
            "time": "协调 1–2 周",
            "resource": "客户项目经理 + 交付",
            "relationship": "客户内部协调压力",
            "opportunity_cost": "并行审批可能返工",
        },
    },
    "expectation_management": {
        "benefit_metrics": ["新里程碑确认", "依赖与风险清单"],
        "cost_breakdown": {
            "time": "重排 1–2 周",
            "resource": "双方项目组",
            "relationship": "可能失去紧迫感",
            "opportunity_cost": "项目延期",
        },
    },
    "relationship_rebuild": {
        "benefit_metrics": ["新关键人后续会议", "需求对齐纪要"],
        "cost_breakdown": {
            "time": "2–4 周",
            "resource": "销售负责人 + 方案",
            "relationship": "重新建立信任",
            "opportunity_cost": "同期减少其他商机投入",
        },
    },
    "internal_referral": {
        "benefit_metrics": ["引荐会完成", "新关键人愿意继续沟通"],
        "cost_breakdown": {
            "time": "1–2 周",
            "resource": "原关键人时间",
            "relationship": "消耗原关系",
            "opportunity_cost": "引荐失败可能影响信任",
        },
    },
    "low_cost_maintain": {
        "benefit_metrics": ["客户持续回应", "出现新需求信号"],
        "cost_breakdown": {
            "time": "每两周一次触达",
            "resource": "销售 + 售前少量投入",
            "relationship": "关系消耗低",
            "opportunity_cost": "项目可能彻底冷却",
        },
    },
}


SELECTION = {
    "budget": {
        "info": ["information_route", "internal_sponsor"],
        "high": ["solution_fit", "information_route"],
        "mid": ["information_route", "solution_fit"],
    },
    "decision_chain": {
        "info": ["path_mapping", "lateral_alignment"],
        "high": ["lateral_alignment", "top_down"],
        "mid": ["path_mapping", "lateral_alignment"],
    },
    "competition": {
        "info": ["value_proof", "standard_binding"],
        "high": ["value_proof", "commercial_hedge"],
        "mid": ["value_proof", "standard_binding"],
    },
    "timeline": {
        "info": ["expectation_management", "process_parallel"],
        "high": ["scope_for_time", "process_parallel"],
        "mid": ["expectation_management", "process_parallel"],
    },
    "relationship": {
        "info": ["low_cost_maintain", "internal_referral"],
        "high": ["relationship_rebuild", "internal_referral"],
        "mid": ["low_cost_maintain", "internal_referral"],
    },
}


def select_archetypes(
    category: str,
    status: str,
    level: str,
    mode: str,
    evidence_count: int = 0,
    gaps_count: int = 0,
) -> list[dict]:
    """Return exactly two archetypes for the main risk.

    ``evidence_count``/``gaps_count`` are optional signals used to avoid an
    action-oriented strategy when the main risk has no supporting evidence.
    """
    if category not in SELECTION:
        raise ValueError(f"unknown category: {category}")
    if (
        mode == "information_insufficient"
        or status in ("uncertain", "absent")
        or (status == "present" and evidence_count <= 0)
    ):
        band = "info"
    elif level in ("high", "critical"):
        band = "high"
    else:
        band = "mid"
    ids = SELECTION[category][band]
    return [ARCHETYPES[archetype_id] for archetype_id in ids]
