# PostgreSQL 数据层

完整的安装和启动步骤见 [团队启动指南](../START_HERE.md)。

- `001` 至 `005` 负责建立商机、拜访、风险快照、预测、策略五张表。
- `python -m database.import_opportunities --init-db` 建表并导入八个内置商机的原始拜访及分析结果。
- `POST /api/opportunities` 创建商机和首条拜访，并触发分析。
- `POST /api/cases/{case_id}/visits` 追加一条拜访并分析。
- `GET /api/cases/{case_id}/visits` 查询已保存的拜访。
- `GET /api/cases/{case_id}/analysis?seq=1` 回查指定拜访的风险快照、结局与策略。
- `POST /api/opportunities/{case_id}/analysis?seq=1` 重试指定拜访的分析。

每份预测引用实际输入的风险快照，策略报告引用同次预测。数据库连接使用本机账户，密码由终端输入。
