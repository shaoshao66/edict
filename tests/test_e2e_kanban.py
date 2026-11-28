#!/usr/bin/env python3
"""端到端测试 kanban_update.py 的清洗+创建+流转全流程

既可以 pytest 运行，也可以 python3 直接运行。

隔离说明：数据文件路径由 tests/conftest.py 通过 EDICT_HOME 指向临时目录，
本文件不再读写仓库里的 data/，也不再 chdir（那会污染整个 pytest 会话）。
"""
import json
import pathlib
import sys

import pytest

_SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent.parent / 'scripts'
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import kanban_update as kb  # noqa: E402
from kanban_update import (  # noqa: E402
    cmd_create, cmd_flow, cmd_state, cmd_done, cmd_confirm, cmd_todo, load,
)


def _get_task(tid):
    return next((x for x in load() if x['id'] == tid), None)


@pytest.fixture(autouse=True)
def _backup_and_restore():
    """每个测试前备份数据，测试后恢复并清理测试任务。"""
    # 用 kb.TASKS_FILE 而不是 import 时拷贝的常量：直接执行本文件时，
    # tests/conftest.py 会在模块 import 之后重绑该路径。
    tasks_file = kb.TASKS_FILE
    backup = tasks_file.read_text(encoding='utf-8')
    yield
    tasks_file.write_text(backup, encoding='utf-8')
    tasks = json.loads(tasks_file.read_text(encoding='utf-8'))
    tasks = [t for t in tasks if not t.get('id', '').startswith('JJC-TEST-')]
    tasks_file.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding='utf-8')


# ── TEST 1: 脏标题(含文件路径+Conversation)应被清洗后创建
def test_dirty_title_cleaned():
    cmd_create('JJC-TEST-E2E-01',
        '全面审查/Users/bingsen/clawd/openclaw-sansheng-liubu/这个项目\nConversation info (xxx)',
        'Zhongshu', '中书省', '中书令',
        '下旨（自动预建）：全面审查/Users/bingsen/clawd/项目')
    t = _get_task('JJC-TEST-E2E-01')
    assert t is not None, "任务应被创建"
    assert '/Users' not in t['title'], f"标题不应含路径: {t['title']}"
    assert 'Conversation' not in t['title'], f"标题不应含Conversation: {t['title']}"
    assert '自动预建' not in t['flow_log'][0]['remark'], f"remark不应含自动预建: {t['flow_log'][0]['remark']}"
    assert '/Users' not in t['flow_log'][0]['remark'], f"remark不应含路径: {t['flow_log'][0]['remark']}"


# ── TEST 2: 纯文件路径标题被拒绝
def test_pure_path_rejected():
    cmd_create('JJC-TEST-E2E-02', '/Users/bingsen/clawd/openclaw-sansheng-liubu/', 'Zhongshu', '中书省', '中书令')
    assert _get_task('JJC-TEST-E2E-02') is None, "纯路径标题应被拒绝"


# ── TEST 3: 正常标题正常创建
def test_normal_title():
    cmd_create('JJC-TEST-E2E-03', '调研工业数据分析大模型应用方案', 'Zhongshu', '中书省', '中书令', '太子整理旨意')
    t = _get_task('JJC-TEST-E2E-03')
    assert t is not None, "正常任务应被创建"
    assert t['title'] == '调研工业数据分析大模型应用方案', f"标题应完整保留: {t['title']}"


# ── TEST 4: flow remark 清洗
def test_flow_remark_cleaned():
    cmd_create('JJC-TEST-E2E-04', '调研工业数据分析大模型应用方案', 'Zhongshu', '中书省', '中书令')
    cmd_flow('JJC-TEST-E2E-04', '太子', '中书省', '旨意传达：审查/Users/bingsen/clawd/xxx项目 Conversation blah')
    t = _get_task('JJC-TEST-E2E-04')
    assert t is not None
    last_flow = t['flow_log'][-1]
    assert '/Users' not in last_flow['remark'], f"remark不应含路径: {last_flow['remark']}"
    assert 'Conversation' not in last_flow['remark'], f"remark不应含Conversation: {last_flow['remark']}"


# ── TEST 5: 太短标题拒绝
def test_short_title_rejected():
    cmd_create('JJC-TEST-E2E-05', '好的', 'Zhongshu', '中书省', '中书令')
    assert _get_task('JJC-TEST-E2E-05') is None, "短标题应被拒绝"


# ── TEST 6: 传旨前缀剥离
def test_prefix_stripped():
    cmd_create('JJC-TEST-E2E-06', '传旨：帮我写技术博客文章关于智能体架构', 'Zhongshu', '中书省', '中书令')
    t = _get_task('JJC-TEST-E2E-06')
    assert t is not None, "任务应被创建"
    assert not t['title'].startswith('传旨'), f"前缀应被剥离: {t['title']}"


# ── TEST 7: state 更新 + org 自动联动
def test_state_update():
    cmd_create('JJC-TEST-E2E-07', '测试状态更新与组织联动功能', 'Zhongshu', '中书省', '中书令')
    cmd_state('JJC-TEST-E2E-07', 'Menxia', '方案提交门下省审议')
    t = _get_task('JJC-TEST-E2E-07')
    assert t is not None
    assert t['state'] == 'Menxia', f"state应为Menxia: {t['state']}"
    assert t['org'] == '门下省', f"org应为门下省: {t['org']}"


# ── TEST 8: done 只推进到 Review（#280 之后不再直接写 Done）
def test_done_enters_review():
    cmd_create('JJC-TEST-E2E-08', '测试任务完成后的审查状态流转', 'Doing', '尚书省', '工部尚书')
    cmd_done('JJC-TEST-E2E-08', '/tmp/output.md', '执行完毕待汇总')
    t = _get_task('JJC-TEST-E2E-08')
    assert t is not None
    assert t['state'] == 'Review', f"state应为Review: {t['state']}"
    assert t['org'] == '尚书省', f"org应回到尚书省: {t['org']}"
    assert t['flow_log'][-1]['to'] == '尚书省', f"末条流转应指向尚书省: {t['flow_log'][-1]}"
    assert 'outputMeta' in t, 'done 应同步写入 outputMeta'


# ── TEST 9: 未进入执行态的 done 被拒绝
def test_done_rejected_from_early_state():
    cmd_create('JJC-TEST-E2E-09', '测试提前上报完成应被拒绝', 'Zhongshu', '中书省', '中书令')
    cmd_done('JJC-TEST-E2E-09', '/tmp/output.md', '不该成功')
    t = _get_task('JJC-TEST-E2E-09')
    assert t['state'] == 'Zhongshu', f"状态不应变化: {t['state']}"
    assert t.get('output', '') == '', '被拒绝时不应写入 output'


# ── TEST 10: 子任务未完成时的 done 被拒绝
def test_done_rejected_with_incomplete_todos():
    cmd_create('JJC-TEST-E2E-10', '测试子任务未完成的收口拦截', 'Doing', '尚书省', '工部尚书')
    cmd_todo('JJC-TEST-E2E-10', '1', '实现接口', 'in-progress')
    cmd_done('JJC-TEST-E2E-10', '/tmp/output.md', '不该成功')
    t = _get_task('JJC-TEST-E2E-10')
    assert t['state'] == 'Doing', f"todos 未完成不应收口: {t['state']}"


# ── TEST 11: Review→Done 属高风险，先落 PendingConfirm 待门下省确认
def test_high_risk_review_to_done_needs_confirm():
    cmd_create('JJC-TEST-E2E-11', '测试完结任务的高风险确认流程', 'Doing', '尚书省', '工部尚书')
    cmd_done('JJC-TEST-E2E-11', '/tmp/output.md', '已完成')
    cmd_state('JJC-TEST-E2E-11', 'Done')
    t = _get_task('JJC-TEST-E2E-11')
    assert t['state'] == 'PendingConfirm', f"应进入待确认: {t['state']}"
    assert t['pending_confirm']['confirm_by'] == 'menxia', t['pending_confirm']
    assert t['pending_confirm']['target_state'] == 'Done', t['pending_confirm']

    cmd_confirm('JJC-TEST-E2E-11', 'approve', '准奏')
    assert _get_task('JJC-TEST-E2E-11')['state'] == 'Done'


# ── TEST 12: 已完成任务不可被覆盖
def test_completed_task_not_overwritable():
    cmd_create('JJC-TEST-E2E-12', '测试已完成任务不可覆盖保护', 'Doing', '尚书省', '工部尚书')
    cmd_done('JJC-TEST-E2E-12', '/tmp/output.md', '已完成')
    cmd_state('JJC-TEST-E2E-12', 'Done')
    cmd_confirm('JJC-TEST-E2E-12', 'approve', '准奏')
    assert _get_task('JJC-TEST-E2E-12')['state'] == 'Done'

    cmd_create('JJC-TEST-E2E-12', '试图覆盖已完成任务的标题内容', 'Zhongshu', '中书省', '中书令')
    t = _get_task('JJC-TEST-E2E-12')
    assert t['state'] == 'Done', f"仍应为Done: {t['state']}"
    assert t['title'] == '测试已完成任务不可覆盖保护', f"标题不应被覆盖: {t['title']}"


# ── 支持直接运行 python3 tests/test_e2e_kanban.py
if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-v']))
