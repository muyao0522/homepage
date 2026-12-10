export interface CaseUiMeta {
  displayName: string
  customer: string
}

/**
 * 官方 features 中没有客户名称与商机名称。
 * 这里仅用于演示界面展示，统一在界面上标记“演示”，不参与分析、导出或结论。
 */
export const CASE_UI_META: Record<string, CaseUiMeta> = {
  case_01: { displayName: '研发数据 MCP 平台', customer: '华东智造集团' },
  case_02: { displayName: '研发数据中台升级', customer: '中新科技股份' },
  case_03: { displayName: '研发知识库试点', customer: '海辰生物' },
  case_04: { displayName: '研发数据治理项目', customer: '北辰医药' },
  case_05: { displayName: '研发数据安全接入', customer: '恒远制造' },
  case_06: { displayName: '研发数据平台一期', customer: '星海装备' },
  case_08: { displayName: '研发数据平台二期', customer: '天工精工' },
  case_09: { displayName: '研发数据平台扩展', customer: '华盛电子' },
}
