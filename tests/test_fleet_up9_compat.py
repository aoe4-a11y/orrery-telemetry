"""Bounded current fleet behavior across an upstream payload refresh."""
from pathlib import Path
from types import SimpleNamespace
import importlib.util
import json
import os
import subprocess
import shlex

import pytest

ROOT=Path(__file__).resolve().parents[1]

def load_compat():
    spec=importlib.util.spec_from_file_location('fleet_compat',ROOT/'scripts/lib/fleet_compat.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def test_existing_dispatchers_stay_default_and_new_core_is_explicit(tmp_path):
    module=load_compat();stack=tmp_path/'stack';(stack/'backups').mkdir(parents=True)
    before={}
    for rel in module.ENTRIES:
        p=stack/rel;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text('#!/bin/sh\n# AGENTSTACK_LIFECYCLE_HOOKS_DIR releases/seat-lifecycle/fixture/hooks\nold-route\n');p.chmod(0o755);before[rel]=p.read_bytes()
    backup=module.snapshot(stack)
    for rel in module.ENTRIES:(stack/rel).write_text('new-core\n')
    module.restore(stack,backup)
    for rel,alternate in module.ENTRIES.items():
        assert (stack/rel).read_bytes()==before[rel]
        assert (stack/alternate).read_text()=='new-core\n'
    assert json.loads((stack/'fleet-compat-up9.json').read_text())['default']=='retained-versioned-fleet'

def test_snapshot_tamper_is_rejected_before_restore(tmp_path):
    module=load_compat();stack=tmp_path/'stack';(stack/'backups').mkdir(parents=True)
    for rel in module.ENTRIES:
        p=stack/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('AGENTSTACK_LIFECYCLE_HOOKS_DIR releases/seat-lifecycle/fixture');p.chmod(0o755)
    backup=module.snapshot(stack);(backup/'hooks/spawn_child.sh').write_text('changed')
    before={rel:(stack/rel).read_bytes() for rel in module.ENTRIES}
    with pytest.raises(ValueError,match='hash mismatch'):module.restore(stack,backup)
    assert all((stack/rel).read_bytes()==value for rel,value in before.items())

def test_fresh_install_has_no_legacy_route(tmp_path):
    module=load_compat();assert module.snapshot(tmp_path) is None

def test_unknown_literal_exports_survive_without_executing(tmp_path):
    source=(ROOT/'scripts/install.sh').read_text()
    start=source.index('# Retain fleet exports outside');end=source.index('lines = ["# Generated',start)
    path=tmp_path/'env.sh';marker=tmp_path/'must-not-exist'
    path.write_text("export EXAMFORGE_HEAVY_SLOTS=1\nexport AGENTSTACK_FLEET_COMPAT=1\nexport AGENTSTACK_PORT=10\nexport LITERAL="+shlex.quote('$(touch '+str(marker)+')')+'\n')
    values={'AGENTSTACK_PORT':'20'}
    exec(source[start:end],{'path':path,'values':values,'shlex':shlex})
    assert values['EXAMFORGE_HEAVY_SLOTS']=='1' and values['AGENTSTACK_FLEET_COMPAT']=='1'
    assert values['AGENTSTACK_PORT']=='20' and not marker.exists()
    assert values['LITERAL'].startswith('$(touch ')

def test_existing_audit_generations_are_never_overwritten(tmp_path):
    runtime=tmp_path/'runtime';logs=runtime/'logs';logs.mkdir(parents=True)
    log=logs/'unmanaged_sessions.jsonl';log.write_text('X'*100)
    previous=log.with_suffix('.jsonl.1');previous.write_text('preserved')
    env=dict(os.environ,AGENTSTACK_POLICY_RUNTIME_DIR=str(runtime),AGENTSTACK_AUDIT_MAX_BYTES='1')
    result=subprocess.run(['/bin/bash','-c','. "$1"; AGENTSTACK_POLICY_RUNTIME_DIR="$2"; agentstack_audit_unmanaged fixture FixtureNewton fixture','fixture',str(ROOT/'hooks/session-identity-policy.sh'),str(runtime)],env=env,capture_output=True,text=True,timeout=15)
    assert result.returncode==0
    assert previous.read_text()=='preserved'
    assert len(list(logs.glob('unmanaged_sessions.jsonl.generation-*')))==1
    assert json.loads(log.read_text())['session_id']=='FixtureNewton'

@pytest.mark.parametrize('suffix',[' · 1 background terminal running · /ps to view · /stop to close',' · 2 background terminals running · /ps to view · /stop to close',' · 1 background t…'])
def test_background_terminal_work_remains_visible(suffix):
    from dashboard import server
    text='• Working (8s • esc to interrupt)'+suffix+'\n\n› \n\n  GPT-6.1 Terra high · Context 100% left · /fixture\n  ? for shortcuts'
    assert server._runtime_activity(text)[0]=='work'

def test_claude_permissions_footer_keeps_idle_composer_current():
    from dashboard import server
    text='Do you want to continue?\n❯ 1. Yes\nPress enter to confirm or esc to cancel\n\n❯ \n⏵⏵ bypass permissions on (shift+tab to cycle)'
    assert server._runtime_activity(text)[0]=='wait'

def test_display_catalog_model_does_not_block_compact():
    from dashboard import terminal_state
    text='› \nGPT-6.1 Terra high · Context 100% left · /fixture\n? for shortcuts'
    result=terminal_state.compact_readiness(text,'codex')
    assert result['state']=='idle' and result['input_empty'] is True

def test_roster_process_model_is_observed_not_registered(monkeypatch):
    from dashboard import server
    monkeypatch.setattr(server,'_agent_process_pid',lambda *args:123)
    monkeypatch.setattr(server.subprocess,'run',lambda *args,**kwargs:SimpleNamespace(returncode=0,stdout='codex --model gpt-6.1-terra -c model_reasoning_effort=high'))
    assert server._seat_codex_model(100,{})==('gpt-6.1-terra','high')

def test_roster_uses_latest_contract_title(tmp_path,monkeypatch):
    from dashboard import server
    monkeypatch.setenv('HOME',str(tmp_path))
    runtime=tmp_path/'.agentstack/runtime/interplay';runtime.mkdir(parents=True)
    task=tmp_path/'task.md';task.write_text('# Synthetic task\n')
    (runtime/'contracts.jsonl').write_text(json.dumps({'seat':'FixtureNewton','id':'OLD','task_file':str(task)})+'\n'+json.dumps({'seat':'FixtureNewton','id':'NEW','task_file':str(task)})+'\n')
    assert server._seat_contract_tasks()=={'FixtureNewton':'NEW — Synthetic task'}
