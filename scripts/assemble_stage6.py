#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, platform, shutil
from pathlib import Path
TARGET="742dae6a43a1e81d673332c32e006d84dbf2ae82"
REQUIRED=("PYTHON_STAGE6_SUMMARY.json","LEAN_DECLARATION_INVENTORY.json","RUST_PYTHON_PARITY_REPORT.json")
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--inputs",type=Path,required=True);ap.add_argument("--collected",type=Path,required=True);ap.add_argument("--workflow-sha",required=True);ap.add_argument("--run-id",required=True);ap.add_argument("--python-result",required=True);ap.add_argument("--lean-result",required=True);ap.add_argument("--rust-result",required=True);a=ap.parse_args();a.collected.mkdir(parents=True,exist_ok=True)
 docs={}; missing=[]; binding=[]
 for name in REQUIRED:
  matches=list(a.inputs.rglob(name))
  if len(matches)!=1: missing.append(f"{name}:count={len(matches)}");continue
  try:d=json.loads(matches[0].read_text())
  except Exception:missing.append(f"{name}:invalid-json");continue
  if d.get("upstream_sha",d.get("target_sha"))!=TARGET or d.get("workflow_sha")!=a.workflow_sha:binding.append(name)
  docs[name]=d;shutil.copyfile(matches[0],a.collected/name)
 for optional in a.inputs.rglob("*.json"):
  if optional.name not in REQUIRED and not (a.collected/optional.name).exists():shutil.copyfile(optional,a.collected/optional.name)
 jobs={"python":a.python_result,"lean":a.lean_result,"rust":a.rust_result}; classes=[]
 if missing or binding:classes.append("WORKFLOW_DEFECT")
 py=docs.get(REQUIRED[0],{});le=docs.get(REQUIRED[1],{});ru=docs.get(REQUIRED[2],{})
 classes += [x.get("classification") for x in py.get("results",[]) if x.get("status")!="passed" and x.get("classification")]
 if le.get("status") not in (None,"COMPILED_SUCCESS"):classes.append(le.get("classification","PROOF_GAP"))
 classes += [x.get("classification") for x in ru.get("results",[]) if x.get("status")!="passed" and x.get("classification")]
 status="PASS" if not missing and not binding and all(v=="success" for v in jobs.values()) else "FAIL"
 env={"schema":"veyra.stage6.run-environment.v1","target_sha":TARGET,"workflow_sha":a.workflow_sha,"run_id":a.run_id,"runner_os":platform.platform(),"job_results":jobs,"missing":missing,"binding_failures":binding,"overall_status":status}
 (a.collected/"RUN_ENVIRONMENT.json").write_text(json.dumps(env,indent=2,sort_keys=True)+"\n")
 lines=["# Linux Stage 6 report","",f"- Target upstream SHA: `{TARGET}`",f"- Workflow SHA: `{a.workflow_sha}`",f"- Run ID: `{a.run_id}`",f"- Overall: **{status}**",f"- Classifications: `{', '.join(sorted(set(classes))) or 'none'}`",f"- Missing/duplicate evidence: `{missing}`",f"- Binding failures: `{binding}`","","## Jobs",""]+[f"- {k}: `{v}`" for k,v in jobs.items()]+["","A passing runtime job is executable evidence only; it does not promote a source declaration to a theorem.",""]
 (a.collected/"LINUX_STAGE6_REPORT.md").write_text("\n".join(lines))
 sums=[]
 for p in sorted(a.collected.glob("*")):
  if p.is_file() and p.name!="ARTIFACT_SHA256SUMS.txt":sums.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}")
 (a.collected/"ARTIFACT_SHA256SUMS.txt").write_text("\n".join(sums)+"\n");return 0
if __name__=="__main__":raise SystemExit(main())
