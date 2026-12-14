# EraTW-Next 非商用许可迁移提案

**草案，尚未生效。** 不替换现行 [MIT 许可证](LICENSE)，也不改变 [第三方声明](THIRD_PARTY_NOTICES.md)。目标是在后续明确标注的版本中，仅对项目有权授权的新增原创内容限制商业使用，同时允许非商用使用、修改和分享。

## 权利范围

- **已经按 MIT 发布的版本：** 保留原许可声明和对应版本；不能通过改许可证追溯取消已经授予的权利。
- **未来项目原创内容：** 经权利人同意后逐路径标注。贡献者提交前须看到适用条款。既有 MIT 代码继续保留原声明，不因与新代码同仓就变成非商用。
- **既有社区贡献：** 若要改为仅按新条款发布，须逐项核实权利人与同意。不确定的内容保留原许可或分开交付。
- **第三方：** 引擎、GPL 编辑器、字体、口上、立绘、声音和同人 IP 各按其来源处理；不在 GPL 部分附加非商用条件。没有分发权的文件不随包。

## 候选条款及生效前检查

候选为 [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)，允许非商用使用、修改与分发，并设有教育等机构例外。若需更严格，须另审条款。采用非商用限制后应描述为源码公开，不称为 [OSI 意义上的开源](https://opensource.org/faq)。

1. 固定旧基线与拟生效版本，逐路径登记权利人、许可证、同意记录和实际发行包内容。现已核对主线 b6f81ce 与 Alpha 候选 86d56d8 的根许可证均为 MIT，且已有外部贡献。
2. 在后续独立 PR 中添加适用范围、授权全文并更新 README、贡献指引和发布说明。未获确认的范围不改许可；不代作者同意。
3. 维护者和相关权利人复核：明确区分新旧文件、保留第三方义务，只在获准范围内对新版本生效。

参考：[上游与授权](docs/UPSTREAM_AND_LICENSING.md) · [MIT 原文](https://opensource.org/license/mit) · [GitHub 关于贡献许可的条款](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service#6-contributions-under-repository-license)
