#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, os, subprocess, time, tomllib
from pathlib import Path
TARGET="742dae6a43a1e81d673332c32e006d84dbf2ae82"
def run(name,cmd,cwd,timeout=1800,failure_class="PROJECT_DEFECT"):
 t=time.time();
 try:p=subprocess.run(cmd,cwd=cwd,env=os.environ.copy(),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False);raw=p.stdout+"\n"+p.stderr;return {"name":name,"status":"passed" if p.returncode==0 else "failed","exit_code":p.returncode,"classification":"passed" if p.returncode==0 else failure_class,"elapsed_seconds":round(time.time()-t,3),"output_sha256":hashlib.sha256(raw.encode()).hexdigest()}
 except subprocess.TimeoutExpired as e:return {"name":name,"status":"failed","exit_code":124,"classification":"ENVIRONMENT_FAILURE","elapsed_seconds":round(time.time()-t,3),"output_sha256":hashlib.sha256(b"").hexdigest()}
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--source",type=Path,required=True);ap.add_argument("--evidence",type=Path,required=True);ap.add_argument("--workflow-sha",required=True);a=ap.parse_args();a.evidence.mkdir(parents=True,exist_ok=True);crate=a.source/"vam/native"
 tc=tomllib.loads((crate/"rust-toolchain.toml").read_text()); cargo=tomllib.loads((crate/"Cargo.toml").read_text()); contract_ok=tc.get("toolchain",{}).get("channel")=="1.95.0" and str(cargo.get("package",{}).get("rust-version"))=="1.83"
 rows=[]
 if contract_ok:
  rows += [run("rustc_1_95",["rustup","run","1.95.0","rustc","--version"],crate,60,"TOOLCHAIN_FAILURE"),run("rustc_1_83",["rustup","run","1.83.0","rustc","--version"],crate,60,"TOOLCHAIN_FAILURE"),run("fmt_1_95",["rustup","run","1.95.0","cargo","fmt","--all","--","--check"],crate,300,"PROJECT_DEFECT"),run("locked_all_1_95",["rustup","run","1.95.0","cargo","test","--locked","--all-targets"],crate,2400,"PROJECT_DEFECT"),run("focused_synthesis_1_95",["rustup","run","1.95.0","cargo","test","--locked","--test","observer_synthesis_v2","--test","observer_worker_replay","--test","observer_benchmark_suite","--test","observer_surprise","--test","grammar_registry_v3","--test","observer_pipeline_replay_v3","--test","observer_synthesis_v3_core","--test","observer_worker_replay_v2","--test","observer_worker_v2","--test","observer_worker_v3","--test","transport_dsl_v3"],crate,1800,"CROSS_LANGUAGE_DRIFT"),run("msrv_check_1_83",["rustup","run","1.83.0","cargo","check","--locked","--all-targets"],crate,1800,"PROJECT_DEFECT")]
 dirty=subprocess.run(["git","-C",str(a.source),"status","--porcelain"],text=True,stdout=subprocess.PIPE,check=False).stdout
 failures=[x["classification"] for x in rows if x["status"]!="passed"]
 top_class="passed" if contract_ok and not dirty and not failures else ("TOOLCHAIN_FAILURE" if not contract_ok or "TOOLCHAIN_FAILURE" in failures else (failures[0] if failures else "PROJECT_DEFECT"))
 payload={"schema":"veyra.stage6.rust-python-parity.v1","upstream_sha":TARGET,"workflow_sha":a.workflow_sha,"toolchain_contract_ok":contract_ok,"source_dirty_after":bool(dirty),"declared_toolchain":"1.95.0","declared_msrv":"1.83","results":rows,"status":"PASS" if top_class=="passed" else "FAIL","classification":top_class,"claims":{"legacy_search_space_1565":"runtime_tested_by_upstream_suite","v2_search_space_230":"runtime_tested_by_upstream_suite","transform_rows_120":"source_or_test_bound_only_unless_named_test_executes","found_exhausted_incomplete":"receipt semantics tested, not mathematical completeness theorem"}}
 (a.evidence/"RUST_PYTHON_PARITY_REPORT.json").write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n");return 0
if __name__=="__main__":raise SystemExit(main())
