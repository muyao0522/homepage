# 07 私有代码仓库链接

> 状态：链接与提交已知；请确认仓库私有可见和最终提交号。要求见老师文档 8.3。

## 仓库信息

| 项目 | 内容 |
|---|---|
| 主仓库 | <https://github.com/wtyjsj/ai-sales-agent> |
| 分支 | `main`、`Final-agent` |
| 当前提交（基础） | `582c174` |
| 镜像仓库 | <https://github.com/muyao0522/homepage/tree/final-project> |
| 提交历史 | 完整 Git 历史（含全链路提交、一键启动、目录规范等） |
| 启动说明 | `README.md`、`交付物/02_完整源代码与启动说明/README.md` |
| 流程配置导出件 | Agent A/B 的 Prompt、路由、阈值、策略模板、schema（见 `交付物/02_.../README.md` 的“配置导出/流程配置件”） |
| 评测脚本 | `evals/` |
| 评测结果 | `evals/results/` |
| 文档 | `docs/` |

## 待确认

1. **私有可见**：老师要求“私有可见的 Git 仓库地址”；请确认 `wtyjsj/ai-sales-agent` 在 GitHub 是 Private（本机匿名访问 GitHub API 得到 404，不能据此下定论，需你在网页确认）；
2. **最终提交**：本交付物目录提交后，提交号会变化；请用最终 `git log -1` 或 `git rev-parse HEAD` 的提交号替换上表；
3. **8.3 要求**：请把老师文档 8.3 的原文发我，我逐条核对是否还有缺项（例如流程配置导出件的具体格式）；
4. **权限**：确认老师/助教账号有仓库读取权限。

## 当前已满足

- 完整提交历史（非只有单个打包文件）；
- 启动说明（README + 02 文档 + 一键脚本）；
- Agent 配置/流程文件（代码内的路由、Prompt、模板、schema）；
- 评测脚本与 354 帧结果；
- 技术文档、评测报告、数据字典、贡献说明。

## 提交前操作

```powershell
cd C:\Users\Muyao\Desktop\sale_agent
git log -1 --format="%H %s"
```

把结果中的提交号填入本页，并确认 GitHub 仓库 Visibility 为 Private。 
