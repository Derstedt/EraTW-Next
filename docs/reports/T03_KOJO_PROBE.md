# T03 / #4：kojo-editor 复用探针（Windows）

**建议：先小适配，保留 ERB 为权威源。** 用已有作者 CLI 在独立副本上做版本检查、差异和恢复；若需编辑器内面板，优先向上游贡献插件。暂不 Fork 整套 IDE，也不把上游代码并入 MIT 仓库。本报告是探针，不是产品内已有该面板的声明。

## 版本及复跑

- 文档基线 `cbc77099260ea2ab1378420f7c94b659f1d8c26e`。联动依赖尚未合入该基线的 [#24 原创测试及作者工具](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/integrations/kojo/next-authoring.test.ts)。
- [固定 kojo-editor 0.4.3](https://github.com/Poboking/kojo-editor/tree/c05f563c640c898f8db07a15d36d52934668fddb)，LFS 已检出，ERB WASM 为 1,259,387 字节。Windows 11 x64、Python 3.13.7、pnpm 11.22.0、Vitest 4.1.11。以下均在隔离目录，原版资料及上游代码不进入本 PR。
- 在同一父目录分别检出 `kojo-t03` 和 `next-t03`，对应上述固定提交。先用 Node 24.19.0 与指定 pnpm 构建，再使用 Node 22.24.0 运行联动（可用 `npm install --prefix t03-node22 --ignore-scripts node-win-x64@22.24.0` 准备独立运行时）。

```powershell
Set-Location kojo-t03
pnpm install --frozen-lockfile
pnpm --filter @kojo/app build
pnpm typecheck
pnpm --filter @kojo/app typecheck
pnpm audit:decoupling
$env:ERATW_NEXT_ROOT = (Resolve-Path ../next-t03).Path
$probe = 'packages/erb-syntax-tree/tests/next-authoring.test.ts'
if (Test-Path $probe) { throw 'Use a fresh checkout' }
Copy-Item ../next-t03/integrations/kojo/next-authoring.test.ts $probe
$node22 = '../t03-node22/node_modules/node-win-x64/bin/node.exe'
$tests = @(
  $probe, 'packages/kernel/tests/io.test.ts', 'packages/kernel/tests/encoding-roundtrip.test.ts',
  'packages/app/tests/external-change.test.ts', 'packages/app/tests/external-change-3way.test.ts',
  'packages/app/tests/save-race.test.ts', 'packages/app/tests/adapter-manifest.test.ts',
  'packages/app/tests/kojo2-editor-mount.test.ts', 'packages/app/tests/kojo2-project-workflow.test.ts',
  'packages/app/tests/kojo2-project-service.test.ts', 'packages/kojo-core/tests/erb-assembly.test.ts',
  'packages/plugins/eratw-adapter/tests/kojo2/erb-assembly.test.ts',
  'packages/plugins/eratw-adapter/tests/artifact.test.ts', 'packages/kojo-project-kit/tests/kojo2-honest-gate.test.ts'
)
& $node22 node_modules/vitest/vitest.mjs run @tests --maxWorkers=4
```

Web 生产构建成功（Vite 报 13.54 s），两套类型检查及解耦 A–D 均通过（审计列 28 插件）。Node 24.19.0 跑联动时 Vitest 子进程报 `Fatal process out of memory: Zone`，单跑也复现；同机改用项目 CI 同代 Node 22.24.0，单跑联动 3/3 通过，合跑上述 14 文件共 229 过、1 跳过（未设真实语料），2.54 s。不能据此断言 Node 24 的具体根因。未跑全上游套件、性能套件、Tauri 安装包、桌面 IPC 或实际游戏；不以定向绿灯覆盖此前性能失败。

## 保存、冲突与反例

1. 原创命令行联动使用真实 WASM 结构解析器解析原生夹具，独立 Python 进程执行读取、提议、Unicode 编辑、再解析、按备份恢复；原字节相等，缺失结构终结符可拒绝。不是 VM 语义验证。
2. 另在 `next-t03` 用 `python -m tools.authoring --workspace <临时副本> --allow-write`，每次 stdin 一条 JSON。原始 ASCII `@SCENE\r\n;one\r\n`，读取版本 A，提议和应用字节区间 `[9,12)` 的 `one` → `two`；提议不写盘，应用版本与提议一致。重复使用 A 应用，退出 2、`conflict`，磁盘仍为新内容；以当前版本和备份 A 执行 restore，逐字节恢复。此处只测 CLI，不主张与任意外部编辑器形成文件系统原子互斥。
3. 单独将 `KOJO_SMOKE_PROJECT` 指向私有 4.910 / CH2024.01 活动 ERB/ERH/CSV 临时副本，用 Node 22 单跑 `packages/kernel/tests/encoding-roundtrip.test.ts`。**该真实语料用例失败**：遍历 2,725 个 ERB（非 ERH），口上域 1,669 个；UTF-8 BOM 2,720、无 BOM 5；1 个口上文件不等。上游 `roundtrip` 辅助函数（该测试第 37–43 行）统一为多数换行，不是实际保存路径。
4. 复核：唯一混合样本含 2,740 个 CRLF、237 个孤立 CR。辅助函数再编码从 101,774 变成 102,011 字节。同一副本用 `FileIOServiceImpl` + 测试 `NodeBridge`，仅授权临时目录，`readText` 后原文 `writeText` 完全相同；在模型开头插入 `;LOCAL\n` 再写，结果恰为原 BOM + `;LOCAL\r\n` + 原剩余字节（101,782）。合成反例 UTF-8 BOM + `@X\r\n;A\r;B\r\n` 对应 14 → 15、无改 14、插入后 22 字节。建议上游将全量辅助函数与实际保存分开断言，不能推断所有修改都无损。

## 接口与取舍

路径均相对上游固定提交，源码证据与测试范围分开：

| 能力 | 入口与边界 |
| --- | --- |
| 游戏适配 | `docs/DEVELOPER-GUIDE.md:184`、`packages/plugins/eratw-adapter/src/plugin.ts:742`：基于 `@kojo/plugin-api` 注册 `game.adapter` 槽；`packages/app/src/adapter-manifest.ts:71` 和 `packages/app/src/bootstrap.ts:515` 是内置装配，未证明存在免构建任意外置插件加载入口。 |
| 索引、保存 | 复用适配器口上目录和 ERB 结构导航；不要把 CST 行列当原始字节偏移。`packages/kernel/src/io.ts:648`、`:1007` 校验授权根、备份、保编码与换行。`packages/app/src/ui/external-change.ts:79` 处理外部变更/三方合并，`save-race.ts:18` 判断保存中模型版本变化。单个副本只设一个写入方，冲突交还作者。 |
| 普通打包 | `packages/kojo-project-kit/src/artifact.ts:317` 原样携带 `.kojo` 2.0，记录 `untranspiledKojo2`，不自动变成游戏可读 ERB；提示与确认面有定向测试。 |
| 专用发布与预览 | `packages/kojo-core/src/project/erb-assembly.ts:250`、`packages/app/src/ui/kojo2-project-workflow.ts:190` 有专用组装与导出端口。测试覆盖完整组装、缺失拒绝和模拟导出端口；`kojo2-editor-mount.test.ts:479` 检查编译结果预览。不等于系统保存对话框、通用逆转译或原 VM 实玩。 |

[上游许可](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/LICENSE)及其根 `package.json` 标明 GPL-3.0-or-later。上游适配实现留上游，本仓仅维护原创协议客户端与探针；进程隔离本身不豁免 GPL。组合分发、修改源码提供及素材许可须由维护者另审。只有上游扩展点确实不足且维护和许可方案明确后才考虑独立分支。本报告回退仅撤出本文件。
