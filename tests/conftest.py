"""测试会话级隔离。

`EDICT_HOME` 必须在测试模块 import 之前设置：`scripts/kanban_update.py` 的
`_BASE` / `TASKS_FILE` / `AUDIT_FILE` 都是 import 时求值的模块级常量，
等测试跑起来再 monkeypatch 已经太晚；`_trigger_refresh()` 还会 fork 子进程。
pytest 保证 conftest.py 先于同目录的测试模块被 import，所以这里的设置有效。

`OPENCLAW_HOME` 作为兜底：`scripts/sync_agent_config.py` 与
`dashboard/server.py` 已改为调用时解析，忘记显式隔离的测试也只会落到
这里的临时目录，不会碰真实的 ~/.openclaw。
"""
import atexit
import os
import pathlib
import shutil
import sys
import tempfile

import pytest

_ROOT = pathlib.Path(tempfile.mkdtemp(prefix="edict-test-"))
_EDICT_HOME = _ROOT / "edict-home"
_DATA = _EDICT_HOME / "data"
_DATA.mkdir(parents=True)
(_DATA / "tasks_source.json").write_text("[]", encoding="utf-8")
# 存在该文件表示 refresh watcher 正在运行，`_trigger_refresh()` 就不会
# fallback 去 Popen 一个指向临时目录、并不存在的刷新脚本。
(_DATA / ".refresh_watcher_pid").write_text("", encoding="utf-8")

os.environ["EDICT_HOME"] = str(_EDICT_HOME)
# 兜底：任何忘记隔离的用例也不会写真实的 ~/.openclaw
os.environ["OPENCLAW_HOME"] = str(_ROOT / ".openclaw")
(_ROOT / ".openclaw").mkdir()
atexit.register(shutil.rmtree, _ROOT, True)


def _rebind_kanban_module() -> None:
    """兜底：模块先于 conftest 被 import 的情况。

    直接执行 `python3 tests/test_e2e_kanban.py` 时，测试模块顶部的
    `import kanban_update` 早于 pytest 加载 conftest，常量已按仓库真实路径
    绑定。这里补一次重绑，让两种运行方式行为一致。
    """
    mod = sys.modules.get("kanban_update")
    if mod is None:
        return
    mod._BASE = _EDICT_HOME
    mod.TASKS_FILE = _DATA / "tasks_source.json"
    mod.AUDIT_FILE = _DATA / "audit_log.json"
    mod._REFRESH_SIGNAL_FILE = _DATA / ".refresh_pending"
    mod.REFRESH_SCRIPT = _EDICT_HOME / "scripts" / "refresh_live_data.py"


_rebind_kanban_module()


_DASHBOARD_ISOLATED: set[str] = set()


@pytest.fixture(autouse=True)
def _isolate_dashboard_state():
    """隔离 dashboard/server.py 的数据目录与刷新副作用。

    `_trigger_refresh()` 会起后台线程跑 `scripts/refresh_live_data.py`，
    该线程可能在测试结束后才写盘 —— 用 monkeypatch 回滚会留下竞态，
    所以这里对已 import 的 server 模块做**进程级**替换，只做一次。
    """
    for name in ("server", "dashboard_server"):
        mod = sys.modules.get(name)
        if mod is None or name in _DASHBOARD_ISOLATED:
            continue
        _DASHBOARD_ISOLATED.add(name)
        data_dir = _ROOT / f"dashboard-data-{name}"
        data_dir.mkdir()
        if hasattr(mod, "DATA"):
            mod.DATA = data_dir
            mod._ACTIVE_TASK_DATA_DIR = None
        if hasattr(mod, "_trigger_refresh"):
            mod._trigger_refresh = lambda: None
