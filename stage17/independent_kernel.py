#!/usr/bin/env python3
"""Stdlib-only, fail-closed Stage 17 checker for raw Discovery-V5/VOR5 bytes.

It imports no Veyra, producer, research JSON fixture, subprocess, or network
module.  The finite grammar, task genesis and terminal calculation below are a
separate transcription of the frozen public source contract.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, sys, tempfile
from pathlib import Path

SUBJECT="26c389e06396f469167c1365853c2793233816db"
TASKS=("hidden-affine-v5","reflection-symmetry-v5","misrepresentation-recovery-v5","diagonal-negative-control-v5","held-out-affine-v5")
SCHEMA="veyra.discovery-observer-synthesis.v5"; PROFILE="affine-parity-reflection-v5"
BOUNDARY="FOUND is the first minimum (declared cost, catalog ordinal) exact partition witness for one generated represented task; every candidate at the incumbent cost is evaluated to count same-cost alternatives, and only a strictly higher-cost suffix is pruned; EXHAUSTED means every cost-admitted catalog candidate was evaluated; CUTOFF is decided before search whenever physical counters cannot cover the complete admitted product; branch-and-bound pruning is justified only by the catalog's monotone intrinsic-cost lower bound and independently reconstructed against an exhaustive implementation"
CATALOG_PIN="cb691d7892fa3235984538c3becd746109d112a597f1a6be52a364011543b7a7"; FAMILY_PIN="48c91d80b21fe93afb96dd91c0e8e7e57c13cd8f7c787c061af61ea5d482ba2c"; PROFILE_PIN="787b4f3b9538f6861a0490ca5d3c89177f4579fc001c35de2d3c358fee1611ba"
SOURCE_BLOB="83efb2646da2fe06effb8abe068bb1a1a2ea6c11"; SOURCE_SHA="24130a490a06a11049e4e790e7d9c7c7dc33fee2b618c81ed4388cc88e88746e"
REQUEST_DOMAIN="veyra.discovery-observer-synthesis.request.v5.binding"; RESULT_DOMAIN="veyra.discovery-observer-synthesis.result.v5.binding"; CANDIDATE_DOMAIN="veyra.discovery-observer-grammar.candidate.v5.binding"; CATALOG_DOMAIN="veyra.discovery-observer-grammar.catalog.v5.binding"; GENERATOR_DOMAIN="veyra.synthetic-discovery-benchmark.generator.v5.binding"; HELD_DOMAIN="veyra.synthetic-discovery-benchmark.held-out-generator.v5.binding"; TASK_DOMAIN="veyra.synthetic-discovery-benchmark.task.v5.binding"; FAMILY_DOMAIN="veyra.synthetic-discovery-benchmark.family.v5.binding"; LOWER_DOMAIN="veyra.discovery-observer-synthesis.lower-bound.v5.binding"; PRUNE_DOMAIN="veyra.discovery-observer-synthesis.prune-proof.v5.binding"; PAYLOAD_DOMAIN="veyra.discovery-replay.autonomous.v5.payload"

class Reject(Exception): pass
def fail(reason:str): raise Reject(reason)
def dsha(domain:str,payload:bytes)->str: return hashlib.sha256(domain.encode("ascii")+b"\0"+payload).hexdigest()
def dbytes(domain:str,payload:bytes)->bytes: return hashlib.sha256(domain.encode("ascii")+b"\0"+payload).digest()
def nat(value:str,upper:int,label:str)->int:
    if not value or not value.isascii() or not value.isdecimal() or (len(value)>1 and value[0]=="0") or len(value)>len(str(upper)): fail(label)
    out=int(value)
    if out>upper: fail(label)
    return out
def boolean(value:str)->bool:
    if value=="true": return True
    if value=="false": return False
    fail("boolean")
def hex64(value:str)->str:
    if len(value)!=64 or any(c not in "0123456789abcdef" for c in value): fail("digest")
    return value
def text(raw:bytes,limit:int,label:str)->str:
    if len(raw)>limit: fail(label+"-limit")
    try: return raw.decode("utf-8")
    except UnicodeDecodeError: fail(label+"-utf8")
def partition(values:list[int])->tuple[int,...]:
    seen={}; return tuple(seen.setdefault(v,len(seen)) for v in values)

def request_decode(raw:bytes)->dict:
    fields=text(raw,1024,"request").split("\0")
    if len(fields)!=6 or fields[0]!=SCHEMA or fields[1] not in TASKS or fields[2]!=PROFILE: fail("request-shape")
    value={"id":fields[1],"maximum":nat(fields[3],64,"request-int"),"candidate_limit":nat(fields[4],2048,"request-int"),"pair_limit":nat(fields[5],245760,"request-int")}
    if min(value["maximum"],value["candidate_limit"],value["pair_limit"])==0 or request_encode(value)!=raw: fail("request-noncanonical")
    return value
def request_encode(v:dict)->bytes: return "\0".join((SCHEMA,v["id"],PROFILE,str(v["maximum"]),str(v["candidate_limit"]),str(v["pair_limit"]))).encode("utf-8")
def result_decode(raw:bytes)->dict:
    fields=text(raw,8192,"result").split("\0")
    if len(fields)!=23 or fields[0]!=SCHEMA or fields[2] not in ("FOUND","EXHAUSTED","CUTOFF") or fields[3] not in ("minimum-catalog-relative-witness","complete-cost-admitted-catalog-exhausted","complete-admitted-product-exceeds-limits") or fields[18] not in ("CALIBRATION","SYNTHETIC_HELD_OUT") or fields[22]!=BOUNDARY: fail("result-shape")
    winner=None
    if fields[16]!="none":
        p=fields[16].split(":")
        if len(p)!=8: fail("winner-shape")
        winner={"ordinal":nat(p[0],2047,"winner-int"),"candidate_digest":hex64(p[1]),"cost":nat(p[2],64,"winner-int"),"gap":nat(p[3],64,"winner-int"),"alternatives":nat(p[4],2047,"winner-int"),"representation":hex64(p[5]),"explanation":hex64(p[6]),"witness":hex64(p[7])}
    optional=lambda s: None if s=="none" else nat(s,245760,"result-int")
    v={"optimized":boolean(fields[1]),"status":fields[2],"detail":fields[3],"candidate_limit":nat(fields[4],2048,"result-int"),"pair_limit":nat(fields[5],245760,"result-int"),"candidates":nat(fields[6],2048,"result-int"),"admissible":nat(fields[7],245760,"result-int"),"evaluated":nat(fields[8],245760,"result-int"),"pruned":nat(fields[9],245760,"result-int"),"cutoff":boolean(fields[10]),"incumbent":optional(fields[11]),"first_pruned":optional(fields[12]),"bound":boolean(fields[13]),"lower":hex64(fields[14]),"prune":hex64(fields[15]),"winner":winner,"task":hex64(fields[17]),"split":fields[18],"profile":hex64(fields[19]),"catalog":hex64(fields[20]),"maximum":nat(fields[21],64,"result-int")}
    if v["evaluated"]>v["admissible"] or v["pruned"]>v["admissible"] or result_encode(v)!=raw: fail("result-noncanonical")
    return v
def result_encode(v:dict)->bytes:
    w=v["winner"]
    winner="none" if w is None else ":".join(map(str,(w["ordinal"],w["candidate_digest"],w["cost"],w["gap"],w["alternatives"],w["representation"],w["explanation"],w["witness"])))
    opt=lambda x:"none" if x is None else str(x)
    return "\0".join(map(str,(SCHEMA,str(v["optimized"]).lower(),v["status"],v["detail"],v["candidate_limit"],v["pair_limit"],v["candidates"],v["admissible"],v["evaluated"],v["pruned"],str(v["cutoff"]).lower(),opt(v["incumbent"]),opt(v["first_pruned"]),str(v["bound"]).lower(),v["lower"],v["prune"],winner,v["task"],v["split"],v["profile"],v["catalog"],v["maximum"],BOUNDARY))).encode("utf-8")

def resp(term:tuple,state:int)->int:
    latent=(term[1]*state+term[2])&15
    return (latent&term[3]).bit_count()&1 if term[0]=="p" else min(latent,(-latent)&15)
def cost(term:tuple)->int: return 1+(term[1]!=1)+(term[2]!=0)+term[3].bit_count() if term[0]=="p" else 4+(term[1]!=1)+(term[2]!=0)
def body(term:tuple)->str: return f"affine-bit-parity:{term[1]}:{term[2]}:{term[3]}" if term[0]=="p" else f"affine-reflection-orbit:{term[1]}:{term[2]}"
def catalog()->list[dict]:
    terms=[("p",m,s,k) for m in range(1,16,2) for s in range(16) for k in range(1,16)]+[("r",m,s,0) for m in range(1,16,2) for s in range(16)]
    rows=[]
    for term in terms:
        rd=dsha(CANDIDATE_DOMAIN,bytes(resp(term,i) for i in range(16))); b=f"{cost(term)}:{body(term)}:{rd}"; rows.append((cost(term),b,term,rd,dsha(CANDIDATE_DOMAIN,b.encode("ascii"))))
    rows.sort(key=lambda x:(x[0],x[1])); out=[{"ordinal":i,"cost":x[0],"term":x[2],"digest":x[4]} for i,x in enumerate(rows)]
    if len(out)!=2048 or dsha(CATALOG_DOMAIN,":".join(x["digest"] for x in out).encode("ascii"))!=CATALOG_PIN: fail("catalog-pin")
    return out
def eligible(row:dict,ident:str)->bool:
    t=row["term"]; m,s,k=t[1:]
    return (ident==TASKS[0] and t[0]=="p" and m!=1 and s!=0 and k.bit_count()>=2) or (ident==TASKS[1] and t[0]=="r" and m!=1 and s!=0) or (ident==TASKS[2] and t[0]=="p" and m>7 and s>7 and k.bit_count()>=3) or (ident==TASKS[4] and t[0]=="p" and m>9 and s>9 and k.bit_count()==2)
def tasks(rows:list[dict])->dict[str,dict]:
    codes={partition([resp(r["term"],i) for i in range(16)]) for r in rows}; negative=next([(bits>>i)&1 for i in range(16)] for bits in range(1,65535) if not bits&1 and partition([(bits>>i)&1 for i in range(16)]) not in codes)
    output={}
    def select(ident:str):
        candidates=[r for r in rows if eligible(r,ident)]
        if ident==TASKS[4]:
            excluded={partition([resp(select(old)["term"],i) for i in range(16)]) for old in TASKS[:3]}; excluded.add(partition(negative)); candidates=[r for r in candidates if partition([resp(r["term"],i) for i in range(16)]) not in excluded]
        domain=HELD_DOMAIN if ident==TASKS[4] else GENERATOR_DOMAIN; return min(candidates,key=lambda r:dsha(domain,r["digest"].encode("ascii")))
    for ident in TASKS:
        held=ident==TASKS[4]; split="SYNTHETIC_HELD_OUT" if held else "CALIBRATION"; target=negative if ident==TASKS[3] else [resp(select(ident)["term"],i) for i in range(16)]; key="catalog-diagonal-first-absent-binary-partition" if ident==TASKS[3] else select(ident)["digest"]; surface=[(5*i+3)&15 for i in range(16)] if ident==TASKS[2] else list(range(16)); flags=(ident==TASKS[0],ident==TASKS[1],ident==TASKS[2],ident==TASKS[3]); gen=dsha(HELD_DOMAIN if held else GENERATOR_DOMAIN,f"{split}:{ident}:{key}:{','.join(map(str,surface))}".encode("ascii")); td=dsha(TASK_DOMAIN,f"{ident}:{split}:{','.join(map(str,surface))}:{','.join(map(str,target))}:{':'.join(str(x).lower() for x in flags)}:{gen}".encode("ascii")); output[ident]={"split":split,"surface":surface,"target":target,"digest":td}
    if dsha(FAMILY_DOMAIN,":".join(output[x]["digest"] for x in TASKS).encode("ascii"))!=FAMILY_PIN: fail("family-pin")
    return output

# The frozen catalog and generated task family are source-derived constants for
# this exact SHA.  Reconstruct them once per kernel process rather than letting
# the adversarial-control loop turn one finite check into repeated search.
# No producer object, decoder, evaluator, or search result is imported here.
FROZEN_ROWS=tuple(catalog())
FROZEN_TASKS=tasks(list(FROZEN_ROWS))
def fits(row:dict,task:dict)->bool: return partition([resp(row["term"],s) for s in task["surface"]])==partition(task["target"])
def expected(request:dict)->bytes:
    rows=FROZEN_ROWS; task=FROZEN_TASKS[request["id"]]; admitted=[r for r in rows if r["cost"]<=request["maximum"]]
    if len(rows)>request["candidate_limit"] or len(admitted)*120>request["pair_limit"]: status,detail,evaluated,winner,cutoff="CUTOFF","complete-admitted-product-exceeds-limits",0,None,True
    else:
        found=next((r for r in admitted if fits(r,task)),None); cutoff=False
        if found is None: status,detail,evaluated,winner="EXHAUSTED","complete-cost-admitted-catalog-exhausted",len(admitted),None
        else:
            evaluated=sum(r["cost"]<=found["cost"] for r in admitted); alts=sum(r["cost"]==found["cost"] and fits(r,task) for r in admitted[:evaluated])-1; t=found["term"]; dig=task["digest"]; represented=bytes(resp(t,s) for s in task["surface"]); winner={"ordinal":found["ordinal"],"candidate_digest":found["digest"],"cost":found["cost"],"gap":found["cost"]-admitted[0]["cost"],"alternatives":alts,"representation":dsha(RESULT_DOMAIN,f"affine-representation:{t[1]}:{t[2]}:{dig}".encode("ascii")),"explanation":dsha(RESULT_DOMAIN,f"exact-represented-equality-partition:{dsha(RESULT_DOMAIN,represented)}:{dig}".encode("ascii")),"witness":dsha(RESULT_DOMAIN,f"{found['digest']}:{dig}:exact-partition".encode("ascii"))}; status,detail="FOUND","minimum-catalog-relative-witness"
    pruned=len(admitted)-evaluated if winner else 0; incumbent=None if winner is None else winner["cost"]; first=admitted[evaluated]["cost"] if pruned else None; lower=dsha(LOWER_DOMAIN,":".join(f"{r['ordinal']}:{r['cost']}:{r['digest']}" for r in admitted).encode("ascii")); suffix=":".join(f"{r['ordinal']}:{r['cost']}:{r['digest']}" for r in admitted[evaluated:]); inc="none" if winner is None else f"{winner['ordinal']}:{winner['cost']}"; prune=dsha(PRUNE_DOMAIN,f"{evaluated}:{inc}:{suffix}".encode("ascii")); v={"optimized":True,"status":status,"detail":detail,"candidate_limit":request["candidate_limit"],"pair_limit":request["pair_limit"],"candidates":len(rows),"admissible":len(admitted)*120,"evaluated":evaluated*120,"pruned":pruned*120,"cutoff":cutoff,"incumbent":incumbent,"first_pruned":first,"bound":(first is None or (incumbent is not None and first>incumbent)),"lower":lower,"prune":prune,"winner":winner,"task":task["digest"],"split":task["split"],"profile":PROFILE_PIN,"catalog":CATALOG_PIN,"maximum":request["maximum"]}; return result_encode(v)

class Cursor:
    def __init__(self,b:bytes): self.b=b; self.i=0
    def take(self,n:int)->bytes:
        if n<0 or self.i+n>len(self.b): fail("vor5-truncated")
        v=self.b[self.i:self.i+n]; self.i+=n; return v
    def u8(self)->int:return self.take(1)[0]
    def u16(self)->int:return int.from_bytes(self.take(2),"big")
    def u32(self)->int:return int.from_bytes(self.take(4),"big")
def vor5(raw:bytes)->tuple[bytes,bytes]:
    if len(raw)>128*1024: fail("vor5-size")
    outer=Cursor(raw); unsigned=outer.take(outer.u32()); payload=outer.take(32); count=outer.u8()
    if not 1<=count<=16: fail("vor5-signatures")
    signatures=[outer.take(96) for _ in range(count)]
    if outer.i!=len(raw) or signatures!=sorted(signatures) or len(set(signatures))!=len(signatures): fail("vor5-trailing-or-signatures")
    if payload!=dbytes(PAYLOAD_DOMAIN,unsigned): fail("vor5-payload")
    c=Cursor(unsigned)
    if c.take(4)!=b"VOR5" or c.u16()!=5: fail("vor5-header")
    rr,rs,rp=c.take(32),c.take(32),c.take(32); profile,custody=c.u8(),c.u8(); worker=[c.take(32) for _ in range(4)]
    if profile!=0 or custody!=0 or any(x!=b"\0"*32 for x in worker): fail("vor5-worker")
    req=c.take(c.u32()); result=c.take(c.u32())
    if len(req)>4096 or len(result)>32768: fail("vor5-inner-size")
    n=c.u8(); manifests=[]
    if not 1<=n<=64: fail("vor5-manifests")
    for _ in range(n):
        kind=c.u8(); name=text(c.take(c.u16()),160,"vor5-label"); dig=c.take(32)
        if kind not in (1,2) or not name or not re.fullmatch(r"[A-Za-z0-9._/+:\\-]+",name) or (kind==1 and (name.startswith("/") or any(x in ("",".","..") for x in name.split("/")))): fail("vor5-manifest-shape")
        manifests.append((kind,name,dig))
    if c.i!=len(unsigned) or manifests!=sorted(manifests): fail("vor5-noncanonical")
    required=[(1,"vam/native/src/observer_synthesis/synthesis_v5.rs",bytes.fromhex(SOURCE_SHA)),(2,"rustc-1.95.0",b"\x32"*32)]
    if manifests!=required or rr!=dbytes(REQUEST_DOMAIN,req) or rs!=dbytes(RESULT_DOMAIN,result): fail("vor5-binding")
    parsed=result_decode(result)
    if rp!=bytes.fromhex(parsed["prune"]): fail("vor5-prune-root")
    return req,result

def strict_json(path:Path)->dict:
    raw=path.read_bytes()
    if len(raw)>65536 or raw.count(b"[")+raw.count(b"{")>128: fail("manifest-size")
    def pairs(rows):
        d={}
        for k,v in rows:
            if k in d: fail("duplicate-json-key")
            d[k]=v
        return d
    try: value=json.loads(raw.decode("ascii"),object_pairs_hook=pairs)
    except (UnicodeError,json.JSONDecodeError): fail("manifest-json")
    if type(value) is not dict: fail("manifest-shape")
    return value
def check_case(task:str,req:bytes,res:bytes,package:bytes)->dict:
    r=request_decode(req)
    if r["id"]!=task or r["maximum"]!=64 or r["candidate_limit"]!=2048 or r["pair_limit"]!=245760: fail("request-contract")
    result_decode(res)
    if expected(r)!=res: fail("semantic-divergence")
    embedded_req,embedded_res=vor5(package)
    if embedded_req!=req or embedded_res!=res: fail("cross-pair")
    out=result_decode(res); return {"task_id":task,"status":out["status"],"winner_ordinal":None if out["winner"] is None else out["winner"]["ordinal"],"request_sha256":hashlib.sha256(req).hexdigest(),"result_sha256":hashlib.sha256(res).hexdigest(),"vor5_sha256":hashlib.sha256(package).hexdigest(),"authentication":"NOT_CHECKED_BY_DESIGN","verdict":"ACCEPT"}
def check_artifact(root:Path)->dict:
    if not root.is_dir() or (root/"raw").is_symlink(): fail("artifact-root")
    status=strict_json(root/"production_status.json")
    if status.get("classification")!="SUCCESS" or status.get("cargo_exit_code")!=0: fail("production-status")
    m=strict_json(root/"production_export.json")
    if m.get("schema")!="veyra.stage17.production-export.v1" or m.get("subject_sha")!=SUBJECT or m.get("raw_member_count")!=15 or m.get("source")!={"commit":SUBJECT,"synthesis_v5_blob":SOURCE_BLOB,"synthesis_v5_sha256":SOURCE_SHA}: fail("manifest-binding")
    if type(m.get("cases")) is not list or [x.get("task_id") for x in m["cases"]]!=list(TASKS): fail("manifest-tasks")
    expected_files={f"{task}.{kind}.bin" for task in TASKS for kind in ("request","result","vor5")}
    entries=list((root/"raw").iterdir()) if (root/"raw").is_dir() else []
    if any((not p.is_file()) or p.is_symlink() or os.lstat(p).st_nlink!=1 for p in entries): fail("artifact-entry")
    files={p.name for p in entries}
    if files!=expected_files: fail("artifact-members")
    cases=[]
    for row in m["cases"]:
        if set(row)!={"task_id","source_ref","request","result","vor5"}: fail("manifest-case-shape")
        values=[]
        for kind in ("request","result","vor5"):
            meta=row[kind]; member=f"raw/{row['task_id']}.{kind}.bin"; path=root/member
            if type(meta) is not dict or set(meta)!={"member","bytes","sha256"} or meta.get("member")!=member or type(meta.get("bytes")) is not int or type(meta.get("sha256")) is not str or not re.fullmatch(r"[0-9a-f]{64}",meta["sha256"]) or not path.is_file() or path.is_symlink() or os.lstat(path).st_nlink!=1 or path.stat().st_size!=meta["bytes"] or hashlib.sha256(path.read_bytes()).hexdigest()!=meta["sha256"]: fail("manifest-member")
            values.append(path.read_bytes())
        cases.append(check_case(row["task_id"],*values))
    return {"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"kernel_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"cases":cases,"positive_accepts":len(cases),"false_acceptances":0,"crashes":0,"verdict":"ACCEPT"}
def mutate(root:Path,control:str)->None:
    raw=root/"raw"; task=TASKS[0]; req=raw/f"{task}.request.bin"; res=raw/f"{task}.result.bin"; vor=raw/f"{task}.vor5.bin"; m=root/"production_export.json"
    data=strict_json(m)
    def reseal(kind:str)->None:
        path={"request":req,"result":res,"vor5":vor}[kind]; meta=data["cases"][0][kind]; meta["bytes"]=path.stat().st_size; meta["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    if control=="REQ_TRAIL": req.write_bytes(req.read_bytes()+b"\0"); reseal("request")
    elif control=="RESULT_TRAIL": res.write_bytes(res.read_bytes()+b"\0"); reseal("result")
    elif control=="VOR_MAGIC": b=bytearray(vor.read_bytes()); b[4]^=1; vor.write_bytes(b); reseal("vor5")
    elif control=="VOR_VERSION": b=bytearray(vor.read_bytes()); b[8]^=1; vor.write_bytes(b); reseal("vor5")
    elif control=="VOR_TRUNC_HEADER": vor.write_bytes(vor.read_bytes()[:3]); reseal("vor5")
    elif control=="VOR_TRUNC_BODY": vor.write_bytes(vor.read_bytes()[:-1]); reseal("vor5")
    elif control=="VOR_TRAIL": vor.write_bytes(vor.read_bytes()+b"\0"); reseal("vor5")
    elif control=="VOR_PAYLOAD": b=bytearray(vor.read_bytes()); b[240]^=1; vor.write_bytes(b); reseal("vor5")
    elif control=="MISSING": (raw/f"{TASKS[-1]}.result.bin").unlink()
    elif control=="EXTRA": (raw/"extra.bin").write_bytes(b"x")
    elif control=="DUP_KEY": m.write_bytes(b'{"x":1,"x":2}')
    else:
        if control=="SHA": data["subject_sha"]="0"*40
        elif control=="BLOB": data["source"]["synthesis_v5_blob"]="0"*40
        elif control=="TASK": data["cases"][0]["task_id"]=TASKS[1]
        elif control=="CROSS_RESULT": shutil.copyfile(raw/f"{TASKS[1]}.result.bin",res); reseal("result")
        elif control=="CROSS_VOR": shutil.copyfile(raw/f"{TASKS[1]}.vor5.bin",vor); reseal("vor5")
        elif control=="INVALID_UTF8": req.write_bytes(b"\xff"+req.read_bytes()[1:]); reseal("request")
        elif control=="OVERSIZED": req.write_bytes(b"x"*1025); reseal("request")
        elif control=="RESULT_COST": res.write_bytes(res.read_bytes().replace(b"\x002048\x00",b"\x002047\x00",1)); reseal("result")
        elif control=="CATALOG": res.write_bytes(res.read_bytes().replace(CATALOG_PIN.encode("ascii"),b"a"*64,1)); reseal("result")
        elif control=="RESEAL": req.write_bytes(req.read_bytes()+b"\0"); reseal("request")
        else: fail("unknown-control")
    if control!="DUP_KEY": m.write_bytes(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii"))
def negatives(root:Path)->dict:
    controls=("REQ_TRAIL","RESULT_TRAIL","VOR_MAGIC","VOR_VERSION","VOR_TRUNC_HEADER","VOR_TRUNC_BODY","VOR_TRAIL","VOR_PAYLOAD","MISSING","EXTRA","DUP_KEY","SHA","BLOB","TASK","CROSS_RESULT","CROSS_VOR","INVALID_UTF8","OVERSIZED","RESULT_COST","CATALOG","RESEAL")
    rows=[]; crashes=0
    for control in controls:
        with tempfile.TemporaryDirectory() as d:
            candidate=Path(d)/"candidate"; shutil.copytree(root,candidate); mutate(candidate,control)
            try: check_artifact(candidate); rows.append({"control_id":"NC-"+control,"verdict":"FALSE_ACCEPT"})
            except Reject as exc: rows.append({"control_id":"NC-"+control,"verdict":"REJECT","reason":str(exc)})
            except Exception: crashes+=1; rows.append({"control_id":"NC-"+control,"verdict":"CRASH"})
    if crashes or any(x["verdict"]!="REJECT" for x in rows): fail("negative-control-failure")
    return {"schema":"veyra.stage17.negative-controls.v1","subject_sha":SUBJECT,"controls":rows,"negative_rejects":len(rows),"false_acceptances":0,"crashes":0,"verdict":"ACCEPT"}
def main()->int:
    p=argparse.ArgumentParser(); p.add_argument("mode",choices=("check","negative")); p.add_argument("--artifact-dir",type=Path,required=True); p.add_argument("--output",type=Path,required=True); a=p.parse_args()
    try: result=check_artifact(a.artifact_dir) if a.mode=="check" else negatives(a.artifact_dir)
    except Reject as e: result={"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"REJECT","first_error":str(e),"false_acceptances":0,"crashes":0}
    except Exception: result={"schema":"veyra.stage17.raw-interop-check.v1","subject_sha":SUBJECT,"verdict":"ERROR","first_error":"internal-exception","false_acceptances":0,"crashes":1}
    a.output.write_bytes(json.dumps(result,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")); return 0 if result["verdict"]=="ACCEPT" else 1
if __name__=="__main__": raise SystemExit(main())
