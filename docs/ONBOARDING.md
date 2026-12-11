# 新贡献者入口

先读本页、[协作 SOP](COLLABORATION_SOP.md)，再读你认领的任务。无需把所有设计文档背下来。
当前交付是协作骨架和技术探针计划，不是已能运行的 Godot 游戏。

## 选择合适的第一项贡献

| 你的情况 | 可以先做 | 暂时不要独立承担 |
|---|---|---|
| 会使用 GPT／Gemini，但不熟悉编程 | 复现步骤、文档修正、合成测试数据、明确预期的工具测试 | 解释器、存档迁移、并发或大批量原文件写入 |
| 会 Git 和一门语言 | 独立索引、Mock UI、契约样例、已有测试下的小修复 | 未讨论的公共 API 改动 |
| 熟悉 C#／Godot | 构建探针、输入桥、线程边界、AVG 客户端 | 未经实测宣称兼容全生态 |
| 熟悉 ERB／口上创作 | 事件梳理、真实使用场景、编辑体验验收、兼容用例 | 把有作者限制的作品直接上传 |
| 不编程 | 授权整理、错误报告、招募文案、UI 测试、教程试读 | 不需要硬写代码来“证明参与” |

具体可接任务见[任务目录](TASK_CATALOG.md)与 GitHub Issues。任务编号不是固定职位。

## 第一轮贡献的操作

1. 注册／登录 GitHub，打开仓库 Issues，选择 Ready 且未认领的任务。
2. 按 SOP 评论认领。看不懂验收标准先说明，维护者应协助拆小，而不是让你猜。
3. 有写权限：建立任务分支。没有写权限：先 Fork，再 clone 自己的 Fork。
4. 只改任务范围；本地验证；提交；推送自己的分支；打开 Draft PR。
5. 贴上实际命令、结果和不确定之处。回应审查，合并后在 Issue 收尾。

使用 GitHub Desktop 也可以完成 Fork／clone、创建分支、查看 diff、提交和 Push；
按钮位置随客户端版本变化，不要求使用某一 IDE 或购买某种模型。

### 命令行示例（从主仓库读代码，有写权限时推同仓库）

```sh
git clone https://github.com/Derstedt/EraTW-Next.git
cd EraTW-Next
git status
git switch main
git pull --ff-only
git switch -c docs/Txx-clear-purpose
python tools/check_repo.py
python -m unittest discover -s tests -v
git diff
# 把下行替换成你实际修改的路径，不要无脑 git add .
git add docs/ONBOARDING.md
git commit -m "docs: clarify contributor onboarding"
git push -u origin docs/Txx-clear-purpose
```

Fork 用户 clone 自己的仓库，并将原仓库设为 `upstream`；从最新 `upstream/main` 建分支，
最终向 `Derstedt/EraTW-Next:main` 提 PR。不会处理冲突时暂停并求助，勿执行网上随机找到的强制重置命令。

## 当前实际需要的环境

仓库管理工具：Git、Python 3.11 或更高；只用 Python 标准库，无 pip 安装步骤。
Windows 上 `python` 不可用但已装 Python Launcher 时，可用 `py -3` 替代。
第一次应运行：

```sh
python --version
python tools/check_repo.py
python -m unittest discover -s tests -v
```

这些检查仅验证文档、契约样例与管理脚本，**不验证 ERB 或 Godot 游戏运行**。
测试失败应附完整错误和 Python／操作系统版本，不要删测试。

Godot、.NET、编辑器 Rust／Node 环境由技术探针确认后写入锁定版本表。
现在不要求所有人同时安装全部工具链；不要因候选 README 提到某版本就推定所有候选相互兼容。

## 游戏材料放在哪里

游戏目录放仓库之外，或本地被忽略的 `.local/`。只读保存一份原始包。
真实游戏、素材、口上、EXE、存档、缓存和 API Key 不提交、不放公共 PR 附件。
下载到自己机器不等于获得再分发权。公开测试使用仓库原创、中性合成样本。

对收到的压缩包，可以只读检查：

```sh
python tools/inspect_archive.py /path/to/your-game.zip
python tools/inspect_archive.py /path/to/your-package.7z
```

本工具不解包、不执行程序；7z 只检查固定头与目录位置，不实现解压。
ZIP 全量 CRC 检查需要额外传 `--crc`，可能读取很多解压数据；不要用于来源不明的压缩炸弹。

## 使用网页 GPT／Gemini

网页模型不一定能读你的 GitHub、执行命令或保留上次上下文。
请提供当前 Issue、基准提交、涉及文件和真实错误，不要只说“实现这个项目”。
从[AI 指南](AI_WORKFLOW.md)复制任务提示词；输出修改后由你确认文件与运行测试。
没有运行能力就写“未运行”，请求他人代测。复制模型说的“全部通过”不算测试记录。

## 第一次提交前

确认改动可解释、没有游戏数据和密钥、没有删掉不认识的逻辑、测试结果可复现。
你不必精通整套引擎，但必须知道这次改了什么、怎么验证、哪些地方仍需别人审查。
