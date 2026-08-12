#!/usr/bin/env python3
from __future__ import annotations

import argparse, hashlib, json, os, platform, shutil, subprocess, sys, time
from pathlib import Path

TARGET = "742dae6a43a1e81d673332c32e006d84dbf2ae82"

def run(name: str, command: list[str], cwd: Path, timeout: int = 1200) -> dict:
    started = time.time()
    try:
        p = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, check=False)
        output = p.stdout + "\n" + p.stderr
        return {"name": name, "status": "passed" if p.returncode == 0 else "failed",
                "exit_code": p.returncode, "classification": "passed" if p.returncode == 0 else "PROJECT_DEFECT",
                "elapsed_seconds": round(time.time()-started, 3),
                "output_sha256": hashlib.sha256(output.encode()).hexdigest()}
    except subprocess.TimeoutExpired as exc:
        raw = (exc.stdout or b"") + (exc.stderr or b"")
        if isinstance(raw, str): raw = raw.encode()
        return {"name": name, "status": "failed", "exit_code": 124,
                "classification": "ENVIRONMENT_FAILURE", "elapsed_seconds": round(time.time()-started, 3),
                "output_sha256": hashlib.sha256(raw).hexdigest()}

def main() -> int:
    ap=argparse.ArgumentParser(); ap.add_argument("--source",type=Path,required=True); ap.add_argument("--work",type=Path,required=True); ap.add_argument("--evidence",type=Path,required=True); ap.add_argument("--workflow-sha",required=True); a=ap.parse_args()
    a.evidence.mkdir(parents=True,exist_ok=True); a.work.mkdir(parents=True,exist_ok=True)
    subprocess.run(["git","-C",str(a.source),"archive",TARGET],stdout=subprocess.PIPE,check=True)
    # Copying to a disposable directory ensures build/tests cannot dirty the fetched tree.
    subprocess.run(["git","-C",str(a.source),"archive","--format=tar",TARGET,"-o",str(a.work/"source.tar")],check=True)
    subprocess.run(["tar","-xf",str(a.work/"source.tar"),"-C",str(a.work)],check=True)
    (a.work/"source.tar").unlink()
    env = os.environ.copy(); env["VEYRA_SOURCE_ROOT"]=str(a.work); env["STAGE6_EVIDENCE_DIR"]=str(a.evidence)
    results=[]
    commands=[
      ("dependency_install",[sys.executable,"-m","pip","install","--disable-pip-version-check","--no-input","--no-cache-dir",".[dev]"],900),
      ("package_build",[sys.executable,"-m","build"],600),
      ("ruff",[sys.executable,"-m","ruff","check","."],600),
      ("focused_bridge_g4",[sys.executable,"-m","pytest","-q","tests/test_observer_realization.py","tests/test_observer_patch_gluing_classification.py","tests/test_g4_oracle_production_adapter.py"],1200),
      ("certificate_entrypoint",[sys.executable,"scripts/certify_veyra.py"],1200),
      ("full_pytest",[sys.executable,"-m","pytest","-q"],2400),
    ]
    for name,cmd,limit in commands:
        old=os.environ.copy(); os.environ.update(env)
        try: results.append(run(name,cmd,a.work,limit))
        finally: os.environ.clear(); os.environ.update(old)
    tech=Path(__file__).resolve().parent
    extra=[("direct_api_replay",tech/"direct_api_replay.py",300),
           ("hostile_bridge_replay",tech/"hostile_bridge_replay.py",600),
           ("independent_g4",tech/"independent_g4_checker.py",600),
           ("g4_production_parity",tech/"compare_g4_production.py",600)]
    for name,script,limit in extra:
        started=time.time()
        p=subprocess.run([sys.executable,str(script)],cwd=tech,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=limit,check=False)
        output=p.stdout+"\n"+p.stderr
        if name in ("independent_g4", "g4_production_parity") and p.returncode==0:
            destination = "INDEPENDENT_G4_RESULTS.json" if name == "independent_g4" else "G4_PRODUCTION_PARITY.json"
            try: (a.evidence/destination).write_text(json.dumps(json.loads(p.stdout),indent=2,sort_keys=True)+"\n")
            except Exception: p=subprocess.CompletedProcess(p.args,2,p.stdout,p.stderr)
        results.append({"name":name,"status":"passed" if p.returncode==0 else "failed","exit_code":p.returncode,
          "classification":"passed" if p.returncode==0 else "THEORY_MISMATCH","elapsed_seconds":round(time.time()-started,3),"output_sha256":hashlib.sha256(output.encode()).hexdigest()})
    freeze=subprocess.run([sys.executable,"-m","pip","freeze","--all"],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    env_report={"schema":"veyra.stage6.environment.v1","target_sha":TARGET,"workflow_sha":a.workflow_sha,"os":platform.platform(),"python":sys.version,"machine":platform.machine(),"dependency_freeze":freeze.stdout.splitlines()}
    (a.evidence/"RUN_ENVIRONMENT_PYTHON.json").write_text(json.dumps(env_report,indent=2,sort_keys=True)+"\n")
    payload={"schema":"veyra.stage6.python.v1","target_sha":TARGET,"workflow_sha":a.workflow_sha,"results":results,"status":"PASS" if all(x["status"]=="passed" for x in results) else "FAIL"}
    (a.evidence/"PYTHON_STAGE6_SUMMARY.json").write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n")
    dirty=subprocess.run(["git","-C",str(a.source),"status","--porcelain"],text=True,stdout=subprocess.PIPE,check=True).stdout
    if dirty: raise SystemExit("fetched upstream became dirty")
    return 0
if __name__=="__main__": raise SystemExit(main())
