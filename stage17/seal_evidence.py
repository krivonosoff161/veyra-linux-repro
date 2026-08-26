#!/usr/bin/env python3
"""Closed-set Stage 17 assembler; it never promotes missing evidence to PASS."""
from __future__ import annotations
import argparse, hashlib, importlib.util, json
from pathlib import Path

_spec=importlib.util.spec_from_file_location("stage17_independent_kernel",Path(__file__).with_name("independent_kernel.py"))
assert _spec is not None and _spec.loader is not None
independent_kernel=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(independent_kernel)

SUBJECT="26c389e06396f469167c1365853c2793233816db"
TASKS=("hidden-affine-v5","reflection-symmetry-v5","misrepresentation-recovery-v5","diagonal-negative-control-v5","held-out-affine-v5")
CONTROLS=("NC-REQ_TRAIL","NC-RESULT_TRAIL","NC-VOR_MAGIC","NC-VOR_VERSION","NC-VOR_TRUNC_HEADER","NC-VOR_TRUNC_BODY","NC-VOR_TRAIL","NC-VOR_PAYLOAD","NC-MISSING","NC-EXTRA","NC-DUP_KEY","NC-SHA","NC-BLOB","NC-TASK","NC-CROSS_RESULT","NC-CROSS_VOR","NC-INVALID_UTF8","NC-OVERSIZED","NC-RESULT_COST","NC-CATALOG","NC-RESEAL")
def load(path:Path)->dict:
    try:
        def pairs(rows):
            out={}
            for key,value in rows:
                if key in out: raise ValueError("duplicate-key")
                out[key]=value
            return out
        value=json.loads(path.read_text(encoding="ascii"),object_pairs_hook=pairs)
        if type(value) is not dict: raise ValueError()
        return value
    except Exception: return {"verdict":"MISSING_OR_MALFORMED"}
def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def kernel_result(root:Path)->dict:
    try: return independent_kernel.check_artifact(root)
    except independent_kernel.Reject as error:
        return {"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"REJECT","first_error":str(error),"false_acceptances":0,"crashes":0}
    except Exception:
        return {"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"ERROR","first_error":"internal-exception","false_acceptances":0,"crashes":1}
def negative_result(root:Path)->dict:
    try: return independent_kernel.negatives(root)
    except independent_kernel.Reject as error:
        return {"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"REJECT","first_error":str(error),"false_acceptances":0,"crashes":0}
    except Exception:
        return {"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"ERROR","first_error":"internal-exception","false_acceptances":0,"crashes":1}
def main()->int:
    p=argparse.ArgumentParser(); p.add_argument("--collected",type=Path,required=True); p.add_argument("--out",type=Path,required=True); p.add_argument("--workflow-sha",required=True); p.add_argument("--run-id",required=True); p.add_argument("--production-result",required=True); p.add_argument("--kernel-result",required=True); p.add_argument("--negative-result",required=True); a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
    prod=load(a.collected/"production"/"production_export.json"); status=load(a.collected/"production"/"production_status.json"); kernel=load(a.collected/"kernel"/"kernel_report.json"); negative=load(a.collected/"negative"/"negative_controls.json")
    required={f"{task}.{kind}.bin" for task in TASKS for kind in ("request","result","vor5")}
    raw=a.collected/"production"/"raw"; raw_names={x.name for x in raw.iterdir() if x.is_file()} if raw.is_dir() else set()
    allowed={"production/production_status.json","production/production_export.json","kernel/kernel_report.json","negative/negative_controls.json"}|{f"production/raw/{x}" for x in required}
    all_nodes=list(a.collected.rglob("*")); actual={x.relative_to(a.collected).as_posix() for x in all_nodes if x.is_file()}
    clean_nodes=not any(x.is_symlink() or (not x.is_file() and not x.is_dir()) for x in all_nodes)
    production_rows=prod.get("cases") if type(prod.get("cases")) is list else []
    prod_ok=(set(prod)=={"schema","subject_sha","source","toolchain","cases","raw_member_count","sanitization"} and prod.get("schema")=="veyra.stage17.production-export.v1" and prod.get("subject_sha")==SUBJECT and prod.get("source")=={"commit":SUBJECT,"synthesis_v5_blob":"83efb2646da2fe06effb8abe068bb1a1a2ea6c11","synthesis_v5_sha256":"24130a490a06a11049e4e790e7d9c7c7dc33fee2b618c81ed4388cc88e88746e"} and type(prod.get("toolchain")) is dict and set(prod["toolchain"])=={"rustc","cargo","cargo_lock_sha256"} and type(prod["toolchain"].get("rustc")) is str and prod["toolchain"]["rustc"].startswith("rustc 1.95.0 ") and type(prod["toolchain"].get("cargo")) is str and prod["toolchain"]["cargo"].startswith("cargo 1.95.0 ") and type(prod["toolchain"].get("cargo_lock_sha256")) is str and len(prod["toolchain"]["cargo_lock_sha256"])==64 and len(production_rows)==5 and [r.get("task_id") for r in production_rows if type(r) is dict]==list(TASKS))
    raw_ok=True; source_hashes={}
    for row in production_rows:
        if type(row) is not dict or set(row)!={"task_id","source_ref","request","result","vor5"} or row.get("source_ref")!="discovery_benchmark_v5.rs:23-73": raw_ok=False; continue
        for kind in ("request","result","vor5"):
            meta=row[kind]; name=f"{row['task_id']}.{kind}.bin"; path=raw/name
            cap={"request":1024,"result":8192,"vor5":128*1024}[kind]
            if type(meta) is not dict or meta.get("member")!=f"raw/{name}" or type(meta.get("bytes")) is not int or not 0<meta["bytes"]<=cap or type(meta.get("sha256")) is not str or len(meta["sha256"])!=64 or not path.is_file() or path.is_symlink() or path.stat().st_nlink!=1 or path.stat().st_size!=meta["bytes"] or sha(path)!=meta["sha256"]: raw_ok=False
            else: source_hashes[(row["task_id"],kind)]=meta["sha256"]
    positive=kernel.get("cases") if type(kernel.get("cases")) is list else []
    positive_ok=(len(positive)==5 and [r.get("task_id") for r in positive if type(r) is dict]==list(TASKS) and all(type(r) is dict and r.get("verdict")=="ACCEPT" and r.get("request_sha256")==source_hashes.get((r.get("task_id"),"request")) and r.get("result_sha256")==source_hashes.get((r.get("task_id"),"result")) and r.get("vor5_sha256")==source_hashes.get((r.get("task_id"),"vor5")) and r.get("authentication")=="NOT_CHECKED_BY_DESIGN" for r in positive))
    controls=negative.get("controls") if type(negative.get("controls")) is list else []
    controls_ok=(len(controls)==len(CONTROLS) and [r.get("control_id") for r in controls if type(r) is dict]==list(CONTROLS) and all(type(r) is dict and set(r)=={"control_id","verdict","reason"} and r.get("verdict")=="REJECT" and type(r.get("reason")) is str and r["reason"] for r in controls))
    status_ok=(set(status)=={"schema","subject_sha","cargo_exit_code","classification","stderr_taxonomy"} and status.get("schema")=="veyra.stage17.production-status.v1" and status.get("subject_sha")==SUBJECT and status.get("classification")=="SUCCESS" and status.get("cargo_exit_code")==0 and type(status.get("stderr_taxonomy")) is list and all(type(x) is str and len(x)<=240 for x in status["stderr_taxonomy"]))
    source_complete=(actual==allowed and clean_nodes and prod_ok and raw_ok and raw_names==required and status_ok and a.production_result=="success")
    recomputed_kernel=kernel_result(a.collected/"production") if source_complete else {"verdict":"NOT_RUN"}
    recomputed_negative=negative_result(a.collected/"production") if source_complete else {"verdict":"NOT_RUN"}
    kernel_matches_recomputation=(kernel==recomputed_kernel)
    negative_matches_recomputation=(negative==recomputed_negative)
    complete=(source_complete and a.kernel_result=="success" and a.negative_result=="success")
    passable=complete and kernel_matches_recomputation and negative_matches_recomputation and kernel.get("schema")=="veyra.stage17.raw-interop-check.v1" and kernel.get("subject_sha")==SUBJECT and kernel.get("verdict")=="ACCEPT" and positive_ok and kernel.get("positive_accepts")==5 and kernel.get("false_acceptances")==0 and kernel.get("crashes")==0 and negative.get("schema")=="veyra.stage17.negative-controls.v1" and negative.get("subject_sha")==SUBJECT and controls_ok and negative.get("verdict")=="ACCEPT" and negative.get("false_acceptances")==0 and negative.get("crashes")==0 and negative.get("negative_rejects")==len(CONTROLS)
    divergence=source_complete and kernel_matches_recomputation and kernel.get("verdict")=="REJECT"
    verdict="REFINEMENT_PROVED_FOR_EXACT_RUNTIME_CONTRACT" if passable else ("RUST_KERNEL_DIVERGENCE_FOUND" if divergence else "ENVIRONMENT_OR_TOOLCHAIN_BLOCKED")
    if passable: failure_class="NONE"
    elif divergence: failure_class="KERNEL_REJECT_ON_COMPLETE_PRODUCTION_EXPORT"
    elif not source_complete: failure_class="PRODUCTION_EXPORT_OR_EVIDENCE_INCOMPLETE"
    elif not kernel_matches_recomputation or not negative_matches_recomputation: failure_class="KERNEL_REPORT_DID_NOT_MATCH_INDEPENDENT_RECOMPUTATION"
    elif kernel.get("verdict")=="ERROR": failure_class="INDEPENDENT_KERNEL_INTERNAL_ERROR"
    elif not controls_ok or negative.get("verdict")!="ACCEPT": failure_class="NEGATIVE_CONTROL_FAILURE"
    else: failure_class="WORKFLOW_OR_EVIDENCE_ASSEMBLY_FAILURE"
    members=[]
    for path in sorted(x for x in a.collected.rglob("*") if x.is_file()):
        members.append({"member":path.relative_to(a.collected).as_posix(),"bytes":path.stat().st_size,"sha256":sha(path)})
    manifest={"schema":"veyra.stage17.evidence-manifest.v1","subject_sha":SUBJECT,"workflow_sha":a.workflow_sha,"run_id":a.run_id,"jobs":{"production_export":a.production_result,"independent_kernel_check":a.kernel_result,"negative_controls":a.negative_result},"members":members,"missing":0 if complete else 1,"extra":0 if actual==allowed else 1,"duplicate":0,"hash_mismatch":0 if raw_ok else 1,"verdict":verdict}
    report={"schema":"veyra.stage17.final-report.v1","subject_sha":SUBJECT,"workflow_sha":a.workflow_sha,"run_id":a.run_id,"event":"workflow_dispatch","verdict":verdict,"failure_class":failure_class,"exported_cases":len(prod.get("cases",[])),"positive_accepts":kernel.get("positive_accepts",0),"negative_rejects":negative.get("negative_rejects",0),"false_acceptances":kernel.get("false_acceptances",None),"crashes":kernel.get("crashes",None),"kernel_recomputed":kernel_matches_recomputation,"negative_controls_recomputed":negative_matches_recomputation,"authentication":"NOT_CHECKED_BY_DESIGN","artifact_manifest":"EVIDENCE_MANIFEST.json","evidence_complete":complete}
    (a.out/"EVIDENCE_MANIFEST.json").write_text(json.dumps(manifest,sort_keys=True,separators=(",",":")),encoding="ascii")
    (a.out/"FINAL_INTEROP_REPORT.json").write_text(json.dumps(report,sort_keys=True,separators=(",",":")),encoding="ascii")
    return 0 if verdict=="REFINEMENT_PROVED_FOR_EXACT_RUNTIME_CONTRACT" else 1
if __name__=="__main__":raise SystemExit(main())
