# 07 私有代码仓库链接

> 已提供私有仓库地址；提交号以 GitHub 页面最新记录为准。

## 仓库信息

| 项目 | 内容 |
|---|---|
| 私有代码仓库 | <https://github.com/wtyjsj/ai-sales-agent> |
| 默认分支 | `main` |
| 同步分支 | `Final-agent` |
| 镜像仓库 | <https://github.com/muyao0522/homepage/tree/final-project> |
| 提交历史 | 完整 Git 历史，含全链路实现、指标优化、目录整理、一键启动、交付物整理等提交 |
| 启动说明 | `README.md`、`交付物/02_完整源代码与启动说明/README.md` |
| 流程配置导出件 | Agent A/B 的路由、Prompt、阈值、策略模板、schema（见 02 文档“配置导出/流程配置件”） |
| 评测脚本 | `evals/` |
| 评测结果 | `evals/results/` |
| 技术文档 | `docs/项目技术文档.md` / `.docx` |
| 交付物索引 | `交付物/00_交付物清单.md` |

## 已满足的检查项

- 仓库地址：<https://github.com/wtyjsj/ai-sales-agent>（用户明确为私有仓库）；
- 完整提交历史：非单个压缩包，包含 `582c174`、`c4cb535` 等提交；
- 启动说明：根目录 README + 02 文档 + 一键启动脚本；
- 流程配置：Agent A/B 的配置、Prompt、模板和 schema 已在代码与文档中；
- 评测脚本与结果：`evals/`、`evals/results/`；
- 技术文档、数据字典、评测报告、团队贡献说明均已入库。

## 提交前最后确认

1. 登录 GitHub，确认 `wtyjsj/ai-sales-agent` 的 Visibility 是 **Private**；
2. 确认老师/助教的 GitHub 账号有读取权限；
3. 如需填写最终提交号，执行：

   ```powershell
   cd C:\Users\Muyao\Desktop\sale_agent
   git log -1 --format="%H %s"
   ```

   把结果填入最终表格；本页不固定提交号，避免文档本身提交后产生不一致；
4. 如果老师文档 8.3 对“流程配置导出件”有固定文件格式要求，请把原文发我，我再补一份导出物。
