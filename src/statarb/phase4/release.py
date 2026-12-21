"""Generate a shareable research bundle without modifying any evidence."""
from pathlib import Path
import json
import shutil
import tempfile
import importlib.metadata
import pandas as pd
from pypdf import PdfReader
from statarb.utils import digest,write_json,write_csv,now_utc
from .evidence import collect,baseline
from .paper import build_paper

def embed(template,data):
    # Prevent authored strings from closing the inert JSON script element.
    js=json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(",",":")).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    if template.count("__EVIDENCE_JSON__")!=1:
        raise ValueError("Invalid dashboard template")
    return template.replace("__EVIDENCE_JSON__",js)

def verify_release(folder):
    obj=json.loads((folder/"release_manifest.json").read_text(encoding="utf-8"))
    if obj["status"]!="PUBLICATION_COMPLETE":
        raise ValueError("Publication not complete")
    for name,sha in obj["files"].items():
        p=folder/name
        if not p.is_file() or digest(p)!=sha:
            raise ValueError(f"Publication artifact changed: {name}")
    pdf=PdfReader(folder/"research_paper.pdf")
    if not 5<=len(pdf.pages)<=8:raise ValueError("Working paper page count outside project scope")
    return obj

def publish(root,author):
    destination=root/"publication"
    if destination.exists():
        raise ValueError("publication/ already exists. Use --verify-only or move that folder aside after review.")
    data=collect(root,author)
    with tempfile.TemporaryDirectory(prefix=".phase4-build-",dir=root) as td:
        folder=Path(td)/"publication";folder.mkdir()
        template=(root/"dashboard"/"report_template.html").read_text(encoding="utf-8")
        (folder/"index.html").write_text(embed(template,data),encoding="utf-8")
        print("Dashboard built from authenticated evidence",flush=True)
        for key,name in [("comparison","results.csv"),("inferences","primary_inference.csv"),("formation","formation_diagnostics.csv"),
                         ("regimes","regime_diagnostics.csv"),("paired","paired_differences.csv"),("bootstrap","bootstrap_intervals.csv")]:
            write_csv(pd.DataFrame(data[key]),folder/name)
        curve_rows=[]
        for key,c in data["curves"].items():
            stage,market,case,model=key.split("/")
            curve_rows.extend({"stage":stage,"market":market,"case":case,"model":model,"date":date,
                               "net_nav_index":net,"gross_same_trade_addback_nav_index":gross,"drawdown":dd}
                              for date,net,gross,dd in zip(c["dates"],c["net"],c["gross_addback"],c["drawdown"]))
        write_csv(pd.DataFrame(curve_rows),folder/"portfolio_paths.csv")
        build_paper(data,folder)
        pdf=PdfReader(folder/"research_paper.pdf")
        if not 5<=len(pdf.pages)<=8 or any(not p.extract_text().strip() for p in pdf.pages):
            raise ValueError(f"Unexpected PDF layout ({len(pdf.pages)} pages)")
        print(f"Working paper built ({len(pdf.pages)} pages)",flush=True)
        (folder/"README.md").write_text((root/"research"/"phase4_release.md").read_text(encoding="utf-8"),encoding="utf-8")
        reqs={n:importlib.metadata.version(n) for n in ("reportlab","pypdf")}
        summary={"status":"PUBLICATION_COMPLETE","created_at_utc":now_utc(),"author":author,
                 "source":data["provenance"],"publication_dependencies":reqs,"paper_pages":len(pdf.pages),
                 "baseline_closed_trades":{s:sum(r["closed_trades"] for r in baseline(data,s)) for s in ("development","validation","holdout")},
                 "primary_holdout_rejections":sum(bool(r["holm_reject"]) for r in data["inferences"] if r["stage"]=="holdout"),
                 "files":{p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()}}
        write_json(folder/"release_manifest.json",summary)
        verify_release(folder)
        shutil.move(str(folder),str(destination))
    return verify_release(destination)
