"""The installer's watcher handover cannot match another seat by tmux prefix."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def test_watcher_handover_keeps_prefix_matched_seat_and_retires_exact_watcher(tmp_path):
    real=shutil.which('tmux');assert real,'real tmux required for this regression'
    source=(ROOT/'scripts/install.sh').read_text();start=source.index('stop_tmux_mail_watcher() {');end=source.index('} # end stop_tmux_mail_watcher',start)+1
    function=source[start:end]
    with tempfile.TemporaryDirectory(prefix='up9-tmux-',dir='/tmp') as short:
        socket=Path(short)/'socket';wrapper=tmp_path/'bin';wrapper.mkdir()
        tmux=wrapper/'tmux';tmux.write_text('#!/bin/sh\nexec "'+real+'" -S "'+str(socket)+'" "$@"\n');tmux.chmod(0o755)
        env=dict(os.environ,PATH=str(wrapper)+':'+os.environ['PATH'],TMUX_TMPDIR=short,AGENTSTACK_MAIL_WATCHER_SESSION='mail-watcher')
        env.pop('TMUX',None)
        def run(*args):return subprocess.run([str(tmux),*args],env=env,capture_output=True,text=True,timeout=10)
        def handover():
            result=subprocess.run(['/bin/bash','-c','say(){ :; };\n'+function+'\nstop_tmux_mail_watcher'],env=env,capture_output=True,text=True,timeout=10)
            assert result.returncode==0,result.stderr
        try:
            assert run('new-session','-d','-s','mail-watcher-other','sleep 60').returncode==0
            assert run('new-session','-d','-s','protected-seat','sleep 60').returncode==0
            handover()
            assert run('has-session','-t','=mail-watcher-other').returncode==0
            assert run('has-session','-t','=protected-seat').returncode==0
            assert run('new-session','-d','-s','mail-watcher','sleep 60').returncode==0
            handover()
            assert run('has-session','-t','=mail-watcher').returncode!=0
            assert run('has-session','-t','=mail-watcher-other').returncode==0
            assert run('has-session','-t','=protected-seat').returncode==0
        finally:
            for name in ['mail-watcher','mail-watcher-other','protected-seat']:run('kill-session','-t','='+name)
