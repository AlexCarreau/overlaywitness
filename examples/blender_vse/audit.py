import hashlib,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
source=sha(root/'render.py')
environment=hashlib.sha256(subprocess.check_output(['blender','--version'])).hexdigest()
for case in ('good','bad','missing'):
 folder='bad' if case=='missing' else case
 manifest=dict(schema=1,width=180,height=320,frame_count=12,fps={'num':60,'den':1},
 source_sha256=source,environment_sha256=environment,pixel_format='rgba8-straight-byte',
 policy={'coverage':'observed-all','safe_rect':[8,24,172,252],
 'require_protect':False,'require_composite':False,'diagnostic_alpha':128,'composite_tolerance':1},
 states=[{'id':f'frame{i}','blank':False,'runs':[[i,i+1]]} for i in range(12)],observations=[])
 for i in range(12):
  if case=='missing' and i==5: continue
  path=f'{folder}/frame_{i+1:04d}.png'
  manifest['observations'].append(dict(frame=i,state=f'frame{i}',source_sha256=source,environment_sha256=environment,
   overlay={'path':path,'sha256':sha(root/path),'encoding':'png-rgba8'}))
 (root/f'{case}.json').write_text(json.dumps(manifest,indent=2)+'\n')
