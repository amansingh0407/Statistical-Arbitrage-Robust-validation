"""File-based research freeze, review checkpoint, and one-attempt holdout guard.

This is a locally auditable workflow, not a cryptographic access-control system.
"""
from __future__ import annotations
import importlib.metadata
from pathlib import Path
import json
import platform
from statarb.utils import digest, now_utc, read_yaml
from statarb.phase2.data import load_settings
from .data import PERIODS

MARKETS=("india","usa")
VALIDATION_COMPLETE="VALIDATION_COMPLETE"
HOLDOUT_COMPLETE="HOLDOUT_COMPLETE"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def create_once(path, payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation avoids silent overwriting of prior research decisions.
    with path.open("x",encoding="utf-8") as f:
        f.write(json.dumps(payload,sort_keys=True,indent=2,allow_nan=False)+"\n")


def settings(root):
    base=load_settings(root)
    protocol=read_yaml(root/"configs"/"phase3.yaml")
    if protocol["periods"]!={k:list(v) for k,v in PERIODS.items()}:
        raise ValueError("Stage dates differ from preregistered 2020–22 / 2023–25 split")
    r=base["research"];p=base["portfolio"];inf=protocol["inference"]
    if r["development_start"]!="2018-01-01" or r["development_end_exclusive"]!="2020-01-01":
        raise ValueError("Phase 2 development dates changed")
    if p["annual_risk_free_bps"]!=0:
        raise ValueError("Primary bootstrap uses zero risk-free rate, unchanged from Phase 2")
    if not 0<inf["alpha"]<1 or not 0<inf["pair_fdr_alpha"]<1 or inf["bootstrap_replicates"]<1000 or inf["primary_block"] not in inf["block_lengths"]:
        raise ValueError("Invalid inference settings")
    return base,protocol


def freeze_fingerprint(root):
    """Hash everything affecting the computation and verified Phase 1/2 handoff."""
    files=[root/"configs"/n for n in ("phase2.yaml","phase3.yaml","india.yaml","usa.yaml")]
    files += [root/"run_phase3.py",root/"src"/"statarb"/"utils.py",root/"research"/"phase3_protocol.md"]
    for phase in ("phase2","phase3"):
        files.extend(sorted((root/"src"/"statarb"/phase).glob("*.py")))
    files+= [root/"outputs"/"phase1_calendar_repair"/"summary.json",
             root/"outputs"/"phase1_membership"/"usa"/"summary.json",
             root/"outputs"/"phase2"/"development"/"summary.json"]
    development=read_json(files[-1])
    for m in MARKETS:
        rec=development[m]
        if rec["status"]!="DEVELOPMENT_RUN_COMPLETE":
            raise ValueError(f"Phase 2 development not complete for {m}")
        if rec["config_sha256"]!=digest(root/"configs"/"phase2.yaml"):
            raise ValueError("Phase 2 settings differ from actual development run")
        # Authenticate the original Phase 2 research evidence (not rerun or tune it).
        market_dir=root/"outputs"/"phase2"/"development"/m
        for rel,h in rec["file_hashes"].items():
            f=market_dir/rel
            if digest(f)!=h:
                raise ValueError(f"Phase 2 output changed: {m}/{rel}")
            files.append(f)
    return {"files":{str(f.relative_to(root)).replace("\\","/"):digest(f) for f in sorted(set(files))},
            "dependencies":{name:importlib.metadata.version(name) for name in ("numpy","pandas","scipy","statsmodels","PyYAML")},
            "python":platform.python_version()}


def verify_artifacts(root, result):
    for rel,h in result["artifact_hashes"].items():
        if digest(root/rel)!=h:
            raise ValueError(f"Validation artifact changed: {rel}")


def preregister(root):
    folder=root/"outputs"/"phase3"
    current=freeze_fingerprint(root)
    path=folder/"study_manifest.json"
    if path.exists():
        saved=read_json(path)
        if saved["fingerprint"]!=current:
            raise ValueError("Study already frozen with different files or dependencies; review before changing anything")
    else:
        create_once(path,{"created_at_utc":now_utc(),"fingerprint":current,
                          "rule":"All primary tests, robustness cases and thresholds fixed before validation; no selection of a winning strategy."})
    return path


def lock_holdout(root):
    folder=root/"outputs"/"phase3"
    manifest=folder/"study_manifest.json";validation=folder/"validation"/"summary.json"
    if not manifest.exists() or not validation.exists():
        raise ValueError("Full validation must be run and reviewed before holdout lock")
    if read_json(manifest)["fingerprint"]!=freeze_fingerprint(root):
        raise ValueError("Frozen protocol or source evidence changed")
    report=read_json(validation)
    if report["status"]!=VALIDATION_COMPLETE or report["mode"]!="full" or set(report["markets"])!=set(MARKETS):
        raise ValueError("Validation is incomplete, provisional or smoke-only")
    if report["study_manifest_sha256"]!=digest(manifest):
        raise ValueError("Validation did not use the frozen protocol")
    verify_artifacts(root,report)
    marker=folder/"holdout_lock.json"
    payload={"locked_at_utc":now_utc(),"study_manifest_sha256":digest(manifest),
             "validation_summary_sha256":digest(validation),
             "rule":"Run baseline and BY-corrected specifications once; retain negative outcomes; no post-holdout tuning."}
    if marker.exists():
        existing=read_json(marker)
        if any(existing[k]!=payload[k] for k in ("study_manifest_sha256","validation_summary_sha256")):
            raise ValueError("Holdout lock already exists with conflicting evidence")
    else:
        create_once(marker,payload)
    return marker


def authorize_holdout(root):
    folder=root/"outputs"/"phase3"
    marker=folder/"holdout_lock.json"
    if not marker.exists():
        raise ValueError("Holdout is locked. First complete validation and explicitly run --stage lock.")
    record=read_json(marker)
    manifest=folder/"study_manifest.json";validation=folder/"validation"/"summary.json"
    if digest(manifest)!=record["study_manifest_sha256"] or digest(validation)!=record["validation_summary_sha256"]:
        raise ValueError("Locked study or validation summary was modified")
    if read_json(manifest)["fingerprint"]!=freeze_fingerprint(root):
        raise ValueError("Frozen code, configuration, dependencies or source evidence changed")
    report=read_json(validation)
    if report["status"]!=VALIDATION_COMPLETE:
        raise ValueError("Validation gate not satisfied")
    verify_artifacts(root,report)
    # Set before opening holdout data; preserves failed attempts for review.
    attempt=folder/"holdout_attempt.json"
    if attempt.exists() or (folder/"holdout").exists():
        raise ValueError("Holdout already attempted or output exists; inspect existing results, do not rerun")
    create_once(attempt,{"attempted_at_utc":now_utc(),"lock_sha256":digest(marker),
                         "rule":"One attempt. Preserve errors and partial results for audit."})
    return manifest
