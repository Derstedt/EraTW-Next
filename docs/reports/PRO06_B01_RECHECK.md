# PRO06：Snow 的只读复验与原创自检

[结论与边界](PRO06_B01.md) · [固定证据](pro06-b01-evidence.json)

仅在已获准、已存在的本地上游 Git 副本使用；不是下载器、补丁器或冻结器。
需要 Python 3.11+ 和支持 `--no-lazy-fetch` 的 Git；本轮验证为 Python 3.13.5 / Git 2.47.3。
[Git 官方说明](https://git-scm.com/docs/git)解释禁用 lazy fetch / replace / optional locks 的作用。
旧版不支持时保留 unknown，不删除保护开关“换绿”。不需要安装 Godot 来做这些静态查询。
真实原生验证仍须另备受信引擎和获准的独立运行副本；不可执行附件中未知 EXE。

## 1. 本地输入与字节探针

`R` 是游戏上游仓库，不是 EraTW-Next；使用受信 Git、Python 和本地仓库配置。
负责人先签认 B 的完整 SHA；B 是 ZIP/组合件则记录原包指纹，不虚构 Git SHA。
两个代码块分别保存为仓外 UTF-8 文件 `pro06_probe.py`、`pro06_selfcheck.py`。
不能将源脚本经 PowerShell 文本管道转换后再算“原始哈希”。

以下探针只读两个固定相对路径，禁止隐式联网，拒绝 shallow/promisor/replace/grafts。
只输出提交、路径、Git blob、字节数和 SHA256，不输出内容、绝对目录、stderr 或端点。
任一请求缺失则整批返回 `unknown` / 2；0 的 `bytes-read-only` 只代表字节取得成功。

```python
"""Read fixed local Git blobs only; success is not a native-game verdict."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PATHS = (
    "ERB/\u30a4\u30d9\u30f3\u30c8\u95a2\u9023/AFTERTRA.ERB",
    "ERB/\u30b3\u30de\u30f3\u30c9\u95a2\u9023/COMF/\u65e5\u5e38\u7cfb/COMF402 \u5c31\u5bdd.ERB",
)

def main():
    if len(sys.argv) < 3 or not sys.argv[1] or any(
        re.fullmatch(r"[0-9a-f]{40}", ref) is None for ref in sys.argv[2:]
    ):
        raise ValueError("require repository and full lowercase commit SHA values")
    repo, refs = sys.argv[1], sys.argv[2:]
    # Do not inherit Git environment redirects, object replacements or tracing.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    command = ["git", "--no-optional-locks", "--no-replace-objects",
               "--no-lazy-fetch", "-c", "core.fsmonitor=false", "-C", repo]

    def git(*args, allowed=(0,)):
        result = subprocess.run(command + list(args), env=env,
                                capture_output=True, timeout=20, check=False)
        if result.returncode not in allowed:
            raise ValueError("git failed (rc=%d); details not emitted" % result.returncode)
        return result

    if git("rev-parse", "--show-object-format").stdout.strip() != b"sha1":
        raise ValueError("requires a SHA-1 repository")
    if git("rev-parse", "--is-shallow-repository").stdout.strip() != b"false":
        raise ValueError("shallow history: unknown")
    partial = git("config", "--get-regexp",
                  r"^(extensions\.partialclone|remote\..*\.promisor)$", allowed=(0, 1))
    if partial.returncode != 1:
        raise ValueError("partial/promisor configuration: unknown")
    if git("for-each-ref", "--format=%(refname)", "refs/replace").stdout.strip():
        raise ValueError("replacement refs: unknown")
    grafts = git("rev-parse", "--path-format=absolute", "--git-path", "info/grafts")
    if os.path.lexists(os.fsdecode(grafts.stdout.rstrip(b"\r\n"))):
        raise ValueError("grafts: unknown")

    rows = []
    for ref in refs:
        actual = git("rev-parse", "--verify", ref + "^{commit}").stdout.decode("ascii").strip()
        if actual != ref:
            raise ValueError("input does not name the exact commit")
        for relative in PATHS:
            entry = git("ls-tree", "-z", ref, "--", relative).stdout
            if not entry.endswith(b"\0") or entry.count(b"\0") != 1:
                raise ValueError("required file missing or ambiguous")
            metadata, name = entry[:-1].split(b"\t", 1)
            mode, kind, oid = metadata.split()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise ValueError("required path is not a regular blob")
            if name != relative.encode("utf-8"):
                raise ValueError("unexpected path")
            raw = git("cat-file", "blob", oid.decode("ascii")).stdout
            header = ("blob %d\0" % len(raw)).encode("ascii")
            if hashlib.sha1(header + raw).hexdigest() != oid.decode("ascii"):
                raise ValueError("blob identity mismatch")
            rows.append({"commit": ref, "path": relative,
                         "git_blob": oid.decode("ascii"), "bytes": len(raw),
                         "sha256": hashlib.sha256(raw).hexdigest()})
    # All-or-nothing output: no partial set can look like full coverage.
    print(json.dumps({"status": "bytes-read-only", "files": rows}, ensure_ascii=True))
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        print(json.dumps({"status": "unknown",
                          "reason": "invalid input or unavailable/untrusted local Git objects"}))
        raise SystemExit(2)
```

PowerShell 7 示例（探针 Python 已在 Linux 执行；此 PowerShell 外壳未在 Windows 实跑）：

```powershell
$R = Read-Host '输入获准的本地游戏上游 Git 根目录，不上传此路径'
$BASE = 'a2e4e2ef49c130b57939faa1ad88d2ad37a0e1a9'
$PRE = '8bfeb0f1bc7206fae20e6aa1278c49cefe32bb95'
$FIX = '6046ceee7a4a4e25beae5c2e227c143076d3aec2'
$B = Read-Host '输入负责人签认的完整 B SHA；未签认则停止'
python -I -S -B .\pro06_probe.py "$R" "$BASE" "$PRE" "$FIX" "$B"
if ($LASTEXITCODE -ne 0) { throw 'unknown：输入、历史或对象不满足；不自动补抓或修改' }
```

先核对全部 commit/path 均有结果，再比较 FIX 与 B 的同路径 SHA256。
不同不等于缺修复（可能是注释/其他改动），相同不等于实际加载和执行通过。
工作区可能是脏的，探针故意只读提交对象；它不证明活动游戏目录等于提交。

## 2. 祖先关系与加载来源

以下只读 Git 查询在无 `GIT_DIR`、`GIT_WORK_TREE`、对象目录或配置注入的受信终端运行，
并先通过上面的完整性检查。不要自动继承 IDE 注入的仓库重定向；不确定就交 Snow 核实。

```powershell
$PSNativeCommandUseErrorActionPreference = $false
$g = @('--no-optional-locks', '--no-replace-objects', '--no-lazy-fetch',
       '-c', 'core.fsmonitor=false', '-C', $R)
git @g merge-base --is-ancestor $BASE $FIX
"base_to_fix_rc=$LASTEXITCODE"
git @g merge-base --is-ancestor $FIX $BASE
"fix_to_base_rc=$LASTEXITCODE"
git @g rev-list --count "$BASE..$FIX"
"count_rc=$LASTEXITCODE"
git @g merge-base --is-ancestor $FIX $B
"fix_to_B_rc=$LASTEXITCODE"
```

公开父链给出的**待本地复验预期**是正向 0、反向 1、count=9 且 rc=0。
祖先查询 0=是、1=否、其他=unknown；命令执行失败不是“不包含”。
没有 FIX 祖先不排除等价移植，有祖先不排除后继回退；不得只看 ancestry。
这组针对真实上游的命令在本会话未执行。

对负责人签认的原包和实际加载目录，仅在本地用 `Get-FileHash -LiteralPath ... -Algorithm SHA256`
核对原始字节。不要输出完整路径。异常即 unknown，PowerShell cmdlet 的异常不能冒用上一次
`$LASTEXITCODE` 判断。以引擎实际加载诊断确认根目录、顺序、作者/DLC、编码、配置及覆盖关系；
字节一致但缺加载证据仍标“静态核实、运行未验”。原生两项反例见结论页。

## 3. 不需要游戏包的可复跑自检

第二块代码只在新建临时目录写原创中性字节和 Git 元数据，不读取上传包，不执行 ERB。
它调用上面同一份探针，逐次比较整个临时仓库（含 .git）的字节快照，验证未提交稿也未被动过。
失败断言不会被吞掉；自检退出 0 只证明文内探针的这些路径，不证明游戏兼容。

```python
"""Run only on a new synthetic temporary repository, never on game data."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

probe = Path(sys.argv[1]).resolve()
paths = runpy.run_path(str(probe))["PATHS"]
env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
with tempfile.TemporaryDirectory(prefix="pro06-original-") as tmp:
    repo = Path(tmp)
    def git(*args):
        return subprocess.run(["git", "-C", tmp, *args], env=env,
                              capture_output=True, check=True, timeout=20).stdout
    git("init", "-q", "--object-format=sha1")
    git("config", "user.name", "PRO06 synthetic")
    git("config", "user.email", "pro06@example.invalid")
    git("config", "core.autocrlf", "false")
    data = (b"\xef\xbb\xbfORIGINAL\r\n" + "\u6c34".encode("utf-8"),
            b"ORIGINAL SECOND\n")
    for name, raw in zip(paths, data):
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    git("add", ".")
    git("commit", "-qm", "original fixture")
    first = git("rev-parse", "HEAD").decode().strip()
    (repo / paths[0]).write_bytes(data[0] + b"\n")
    git("add", ".")
    git("commit", "-qm", "one-byte change")
    second = git("rev-parse", "HEAD").decode().strip()
    git("rm", "-q", "--", paths[1])
    git("commit", "-qm", "missing required path")
    missing = git("rev-parse", "HEAD").decode().strip()
    (repo / paths[0]).write_bytes(b"uncommitted original work")
    (repo / "untracked.txt").write_bytes(b"preserve this too")
    def snapshot():
        return {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in repo.rglob("*") if p.is_file()}
    def run(label, refs, expected, repository=repo):
        before = snapshot()
        p = subprocess.run([sys.executable, "-I", "-S", "-B", str(probe),
                            str(repository), *refs], capture_output=True, timeout=30)
        assert p.returncode == expected, (label, p.returncode)
        assert not p.stderr, (label, "unexpected stderr")
        assert snapshot() == before, (label, "repository bytes changed")
        value = json.loads(p.stdout)
        if expected == 2:
            assert value["status"] == "unknown" and "files" not in value
            assert tmp not in p.stdout.decode()
        print(label, p.returncode)
        return value
    out = run("normal raw bytes", [first], 0)
    assert len(out["files"]) == 2
    for row, raw in zip(out["files"], data):
        assert row["sha256"] == hashlib.sha256(raw).hexdigest()
        assert row["bytes"] == len(raw)
    out = run("one-byte change", [first, second], 0)
    assert out["files"][0]["sha256"] != out["files"][2]["sha256"]
    assert out["files"][1]["sha256"] == out["files"][3]["sha256"]
    run("no commit", [], 2)
    run("symbolic ref", ["HEAD"], 2)
    run("missing object", ["f" * 40], 2)
    run("missing path", [first, missing], 2)
    run("not a repository", [first], 2, repo / "absent")
    (repo / ".git" / "shallow").write_text(first + "\n", encoding="ascii")
    run("shallow history", [first], 2)
    (repo / ".git" / "shallow").unlink()
    git("config", "remote.local.promisor", "true")
    run("promisor", [first], 2)
    git("config", "--unset", "remote.local.promisor")
    git("replace", first, second)
    run("replacement", [first], 2)
    git("replace", "-d", first)
    (repo / ".git" / "info" / "grafts").write_text(first + "\n", encoding="ascii")
    run("grafts", [first], 2)
    print("11 original Git cases passed; no game/ERB/native claim.")
```

```text
python -I -S -B pro06_selfcheck.py pro06_probe.py
```

本轮实际退出 0，11 项：正常字节/一字节变更各 rc=0；无 commit、符号 ref、缺对象、
缺路径、非仓库、shallow、promisor、replace、grafts 各 rc=2；stderr 为空。
成功样本保留 BOM/CRLF/Unicode，变异只改一字节；失败输出不附半套 files。
公共 CI 的原有管理检查不会自动执行 Markdown 中的代码块，二者证据分列。

## 4. 接收单

```text
核对时间 / 核验人：
B 签认来源与完整 SHA，或原包大小/SHA256：
原引擎 / 方言 / 配置 / 构建指纹：
BASE/PRE/FIX/B 的两文件字节摘要和完整性检查：
祖先关系退出码、历史范围：
AFTERTRA：已包含 / 需叠加 / 不适用 / 未知；语义证据：
COM402：已包含 / 需叠加 / 不适用 / 未知；语义证据：
实际加载来源与字节的对应证据：
原生日终：目标前后值 / 非目标哨兵 / 采样点 / not-run、failed、passed 或 unknown：
原生就寝：原生收益 / 局部入账差 / 显示值 / 条件假反例 / 结果：
引擎、脚本、素材、字体的权利缺件：
接收与冻结决定（仅负责人填写）：
```

表内私人路径、原文、存档和日志留在本地；只回传获准的元数据及原创反例。
拒绝或缺件不自动修复，不应用 overlay。删除仓外自检脚本即可撤出；
临时原创仓库由自检自动清理，不涉及真实工作区。
