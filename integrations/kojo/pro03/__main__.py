"""03-K04 companion. Existing roots are read-only; --practice creates a new neutral copy."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

SAMPLE = Path(__file__).parent / "sample"


def make_sample(destination: Path) -> Path:
    """Create only a new, explicitly named copy of the original neutral fixture."""
    destination = destination.absolute()
    # mkdir's exclusive creation, not exists()+overwrite, is the boundary.
    destination.mkdir()
    # On failure retain the new partial directory; never delete concurrent files.
    shutil.copytree(SAMPLE / "ERB", destination / "ERB")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--workspace", type=Path, help="显式选择独立作者副本；仍只读。")
    group.add_argument("--make-sample", type=Path, metavar="NEW_DIRECTORY",
                       help="只在不存在的新目录创建原创练习副本，然后退出。")
    group.add_argument("--practice", type=Path, metavar="NEW_DIRECTORY",
                       help="新建原创练习副本并启动窗口；仅此副本可逐次确认保存/恢复。")
    args = parser.parse_args()
    if args.make_sample:
        try:
            path = make_sample(args.make_sample)
        except OSError as error:
            print(f"样例未完成，未覆盖已有目录：{error}", file=sys.stderr)
            return 2
        print(f"原创练习副本：{path}\n用 --workspace 显式选择它；本面板不会保存脚本。")
        return 0
    try:
        import tkinter as tk
        from .panel import Panel
    except ImportError:
        print("缺少 Python 的 Tk 组件；本片不自动安装依赖。", file=sys.stderr)
        return 2
    try:
        window = tk.Tk()
    except tk.TclError as error:
        print(f"无法启动真实窗口：{error}；不能将服务测试冒充 UI 通过。", file=sys.stderr)
        return 2
    panel = Panel(window)
    if args.practice is not None:
        panel.open_practice(args.practice)
        if panel.client is None:
            print(panel.status.get(), file=sys.stderr)
            panel.close(force=True)
            return 2
    elif args.workspace is not None:
        panel.open_workspace(args.workspace)
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
