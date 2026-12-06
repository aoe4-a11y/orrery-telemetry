"""Keep an already installed versioned fleet route while updating its upstream alternative.

Only executable source is copied. Runtime identities and credentials are never read.
A fresh install follows upstream unchanged; an existing versioned route remains default.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import tempfile

ENTRIES = {'hooks/spawn_child.sh':'hooks/spawn_child.upstream.sh',
           'hooks/cleanup-child-agent.sh':'hooks/cleanup-child-agent.upstream.sh',
           'bin/agentstack-preregister-child':'bin/agentstack-preregister-child.upstream'}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def snapshot(install):
    spawn=install/'hooks/spawn_child.sh'
    if not spawn.is_file() or 'AGENTSTACK_LIFECYCLE_HOOKS_DIR' not in spawn.read_text():
        return None
    # A core launcher merely referencing the variable is not a fleet dispatcher.
    if 'releases/seat-lifecycle/' not in spawn.read_text():
        return None
    for rel in ENTRIES:
        path=install/rel
        if path.is_symlink() or not path.is_file():
            raise ValueError('fleet entry must be a regular installed source: '+rel)
    backup=Path(tempfile.mkdtemp(prefix='fleet-compat-',dir=install/'backups'))
    rows=[]
    for rel in ENTRIES:
        target=backup/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(install/rel,target)
        rows.append({'path':rel,'sha256':digest(target)})
    (backup/'manifest.json').write_text(json.dumps(rows,indent=2)+'\n')
    return backup

def restore(install,backup):
    rows=json.loads((backup/'manifest.json').read_text())
    if {r['path'] for r in rows} != set(ENTRIES):
        raise ValueError('fleet snapshot entry set changed')
    for row in rows:
        if digest(backup/row['path']) != row['sha256']:
            raise ValueError('fleet snapshot hash mismatch: '+row['path'])
    for rel,alternate in ENTRIES.items():
        src=install/rel;dest=install/alternate
        if src.is_symlink() or dest.is_symlink():
            raise ValueError('fleet alternate must not be a symlink: '+rel)
        shutil.copy2(src,dest)
        temporary=src.with_name(src.name+'.fleet-new')
        shutil.copy2(backup/rel,temporary)
        os.replace(temporary,src)
        if digest(src) != next(r['sha256'] for r in rows if r['path']==rel):
            raise ValueError('fleet restored source hash mismatch: '+rel)
    (install/'fleet-compat-up9.json').write_text(json.dumps({'entries':rows,'default':'retained-versioned-fleet','upstream':'explicit-opt-in'},indent=2)+'\n')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('operation',choices=['snapshot','restore']);parser.add_argument('--install',type=Path,required=True);parser.add_argument('--backup',type=Path)
    args=parser.parse_args()
    if args.operation=='snapshot':
        path=snapshot(args.install)
        if path:print(path)
    else:
        if args.backup is None:parser.error('--backup required')
        restore(args.install,args.backup)
if __name__=='__main__':main()
