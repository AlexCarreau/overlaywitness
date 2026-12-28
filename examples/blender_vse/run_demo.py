"""Run a small original Blender VSE title-strip alpha QA demonstration."""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, sys
P=pathlib.Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--wheel',type=P,required=True,help='exact released OverlayWitness 0.2.1 wheel')
parser.add_argument('--output-dir',type=P,required=True,help='new directory; existing path is refused')
a=parser.parse_args()
wheel=a.wheel.resolve()
expected_digest='db4762da00f7e0d297903d9b8c43aaca19a553f73287e8888d9d14539c457809'
if hashlib.sha256(wheel.read_bytes()).hexdigest()!=expected_digest: parser.error('released wheel digest mismatch')
import PIL
out=a.output_dir.resolve()
out.mkdir()
here=P(__file__).resolve().parent
for n in ('render.py','audit.py'):
 shutil.copyfile(here/n,out/n)
for n in ('good','bad'): (out/n).mkdir()
env=os.environ.copy(); env['TMPDIR']=str(out); env['PYTHONDONTWRITEBYTECODE']='1'
env['PYTHONPATH']=str(wheel)
command=['blender','-b','--factory-startup','-t','1','--python-exit-code','3','--python',str(out/'render.py'),'--',str(out)]
with (out/'blender.log').open('w') as f:
 subprocess.run(command,env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=40)
subprocess.run([sys.executable,str(out/'audit.py')],env=env,check=True,timeout=10)
expected={'good':(0,'PASS',[]),'bad':(1,'FAIL',[('empty-active',4),('empty-active',5)]+[('outside-safe',i) for i in range(6,12)]),'missing':(2,'INVALID',[])}
summary={}
for case,(want_rc,want_status,want_findings) in expected.items():
 r=subprocess.run([sys.executable,'-m','overlaywitness','check',str(out/f'{case}.json')],env=env,capture_output=True,timeout=30)
 (out/f'{case}.receipt.json').write_bytes(r.stdout)
 (out/f'{case}.stderr').write_bytes(r.stderr)
 j=json.loads(r.stdout)
 actual=[(f['code'],f['frame']) for f in j.get('findings',[])]
 assert (r.returncode,j['status'],actual)==(want_rc,want_status,want_findings), j
 if case!='missing': assert j['observed_count']==12 and j['coverage']=='observed-all',j
 else: assert j['coverage']=='not-certified',j
 assert j['native_render_proven'] is False
 summary[case]={'exit':r.returncode,'status':j['status'],'coverage':j['coverage'],'observed':j.get('observed_count'),'findings':actual}
summary['environment']={'blender_version':subprocess.check_output(['blender','--version'],text=True).splitlines()[0],
 'python_version':sys.version.split()[0],'pillow_version':PIL.__version__,'wheel_sha256':expected_digest,
 'scope':'original synthetic VSE title strip PNG export; no proof of external adoption or native authenticity by the CLI'}
(out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
