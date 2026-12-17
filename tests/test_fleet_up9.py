"""Current fleet contracts at the 2026.11.30 cutover boundary."""
from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('entry', ['hooks/spawn_child.sh','bin/agent-start','bin/agent-start-codex','bin/agentstack-resume'])
def test_fleet_memory_refusal_precedes_entry_effects(tmp_path, entry):
    home = tmp_path/'home'; home.mkdir()
    stack = home/'.agentstack'; (stack/'bin').mkdir(parents=True)
    marker = tmp_path/'gate-called'
    gate = stack/'bin/agentstack-memory-budget'
    gate.write_text('#!/bin/sh\nprintf admit > "'+str(marker)+'"\nexit 75\n'); gate.chmod(0o755)
    env = dict(os.environ, HOME=str(home), AGENTSTACK_HOME=str(stack), AGENTSTACK_FLEET_COMPAT='1')
    cmd = [sys.executable, str(ROOT/entry)] if entry.endswith('resume') else ['/bin/bash', str(ROOT/entry)]
    result = subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=20)
    assert result.returncode == 75, result.stderr
    assert marker.read_text() == 'admit'
    assert not (stack/'runtime').exists()

def test_runtime_delivery_admission_precedes_provider_execution(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('up9_runtime_delivery', ROOT/'bin/lib/runtime_delivery.py')
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    cls = next(v for v in vars(module).values() if isinstance(v,type) and hasattr(v,'memory_admit'))
    stack=tmp_path/'stack';(stack/'bin').mkdir(parents=True)
    gate=stack/'bin/agentstack-memory-budget';gate.write_text('#!/bin/sh\nexit 75\n');gate.chmod(0o755)
    client=SimpleNamespace(config={'agentstack_home':str(stack)})
    obj=object.__new__(cls);obj.client=client
    with pytest.raises(SystemExit) as failure:obj.memory_admit()
    assert failure.value.code==75

def test_legacy_token_requires_formal_receipt_positive_and_negative(tmp_path):
    from hooks import child_resume
    source=tmp_path/'handoff';source.write_text('synthetic-owner');source.chmod(0o600)
    binding=tmp_path/'handoff.binding.json'
    args=dict(project_key='/fixture',program='codex',generation='a'*32,source=source,binding=binding)
    with pytest.raises(child_resume.ResumeStateError):
        child_resume.stage_registration(tmp_path/'runtime','FixtureNewton',**args)
    assert source.read_text()=='synthetic-owner'
    binding.write_text(json.dumps({'agent_id':73,'agent_name':'FixtureNewton','project_key':'/fixture','program':'codex'}));binding.chmod(0o600)
    token=child_resume.stage_registration(tmp_path/'runtime','FixtureNewton',**args)
    assert token.read_text()=='synthetic-owner'
