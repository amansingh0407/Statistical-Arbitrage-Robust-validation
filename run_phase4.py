"""Read-only final publication of the completed locked research. No backtests."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author",default="Independent researcher",help="Name displayed on the working paper")
    parser.add_argument("--verify-only",action="store_true",help="Verify the existing publication hashes (no changes)")
    args=parser.parse_args()
    if not args.author.strip() or len(args.author)>100:parser.error("Author must be 1-100 characters")
    from statarb.phase4.release import publish,verify_release
    from statarb.phase4.evidence import authenticate
    if args.verify_only:
        _,source=authenticate(ROOT)
        result=verify_release(ROOT/"publication")
        if result["source"]!=source:raise ValueError("Publication no longer matches authenticated research evidence")
        print("PUBLICATION_VERIFIED")
    else:
        result=publish(ROOT,args.author.strip())
        print("Status: PUBLICATION_COMPLETE")
    print(f"Dashboard: {ROOT/'publication'/'index.html'}")
    print(f"Paper: {ROOT/'publication'/'research_paper.pdf'} ({result['paper_pages']} pages)")
    print(f"Manifest: {ROOT/'publication'/'release_manifest.json'}")
    return 0

if __name__=="__main__":
    try:sys.exit(main())
    except Exception as exc:
        print(f"BLOCKED: {exc}",file=sys.stderr)
        sys.exit(1)
