#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, tempfile
from pathlib import Path
TARGET="742dae6a43a1e81d673332c32e006d84dbf2ae82"; VERSION="4.30.0-rc2"; COUNT=45
DECL=re.compile(r"^(?:private\s+|protected\s+)?(theorem|lemma|axiom|def)\s+([A-Za-z0-9_'.]+)",re.M)
IMPORT=re.compile(r"^import\s+(.+?)\s*$",re.M)
def h(raw:bytes)->str:return hashlib.sha256(raw).hexdigest()
def main()->int:
 ap=argparse.ArgumentParser();ap.add_argument("--source",type=Path,required=True);ap.add_argument("--evidence",type=Path,required=True);ap.add_argument("--lean-bin",type=Path,required=True);ap.add_argument("--workflow-sha",required=True);a=ap.parse_args();a.evidence.mkdir(parents=True,exist_ok=True)
 root=a.source/"proofs/lean"; files={p.stem:p for p in root.glob("*.lean")}; contract=(a.source/"scripts/check_lean_sources.py").read_text()
 contract_ok=VERSION in contract and "EXPECTED_SOURCE_COUNT = 45" in contract and len(files)==COUNT
 try: ver=subprocess.run([str(a.lean_bin),"--version"],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
 except OSError as exc: ver=subprocess.CompletedProcess([str(a.lean_bin),"--version"],127,"",str(exc))
 version_ok=ver.returncode==0 and VERSION in ver.stdout
 deps={n:{x for row in IMPORT.findall(p.read_text()) for x in row.split() if x in files} for n,p in files.items()}; order=[]; pending=dict(deps)
 while pending:
  ready=sorted(n for n,d in pending.items() if d<=set(order))
  if not ready: break
  for n in ready:order.append(n);del pending[n]
 rows=[]; file_status={}
 with tempfile.TemporaryDirectory(prefix="lean-stage6-") as td:
  env=os.environ.copy();env["LEAN_PATH"]=os.pathsep.join((td,str(root)))
  if contract_ok and version_ok and not pending:
   for n in order:
    try:
     p=subprocess.run([str(a.lean_bin),"-DwarningAsError=true","-o",str(Path(td)/(n+".olean")),str(files[n])],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300,check=False)
     raw=p.stdout+b"\n"+p.stderr; file_status[n]={"compiled_success":p.returncode==0,"exit_code":p.returncode,"classification":"passed" if p.returncode==0 else "PROOF_GAP","log_sha256":h(raw)}
    except (OSError,subprocess.TimeoutExpired) as exc:
     raw=str(exc).encode();file_status[n]={"compiled_success":False,"exit_code":124 if isinstance(exc,subprocess.TimeoutExpired) else 127,"classification":"TOOLCHAIN_FAILURE","log_sha256":h(raw)}
 for n,p in sorted(files.items()):
  status=file_status.get(n,{"compiled_success":False,"exit_code":None,"log_sha256":None}); text=p.read_text()
  for kind,name in DECL.findall(text): rows.append({"module":n,"kind":kind,"name":name,"source_present":True,"source_sha256":h(p.read_bytes()),**status})
 all_ok=len(file_status)==COUNT and all(x["compiled_success"] for x in file_status.values())
 status="COMPILED_SUCCESS" if all_ok else ("TOOLCHAIN_FAILURE" if not version_ok or not contract_ok or any(x.get("classification")=="TOOLCHAIN_FAILURE" for x in file_status.values()) else "PROOF_GAP")
 payload={"schema":"veyra.stage6.lean.v1","upstream_sha":TARGET,"workflow_sha":a.workflow_sha,"toolchain":"leanprover/lean4:v4.30.0-rc2","lean_version":ver.stdout.strip(),"contract_ok":contract_ok,"source_file_count":len(files),"compiled_file_count":sum(x["compiled_success"] for x in file_status.values()),"status":status,"classification":status,"declarations":rows,"file_results":file_status}
 (a.evidence/"LEAN_DECLARATION_INVENTORY.json").write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n")
 return 0
if __name__=="__main__":raise SystemExit(main())
