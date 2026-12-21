"""Seven-section PDF working paper and editable Markdown source, derived from output evidence."""
from __future__ import annotations
from pathlib import Path
from xml.sax.saxutils import escape
import numpy as np
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,KeepTogether
from reportlab.graphics.shapes import Drawing,Line,String,PolyLine
from .evidence import baseline,NAMES,MODELNAMES,LABELS,MARKETS,MODELS

INK=colors.HexColor("#152c43"); MUTED=colors.HexColor("#536b7b"); TEAL=colors.HexColor("#127e83")
PALETTE={"distance":"#127e83","cointegration":"#4069b1","kalman":"#b57939"}
STYLES={
 "title":ParagraphStyle("title",fontName="Times-Bold",fontSize=28,leading=31,textColor=INK,spaceAfter=14),
 "section":ParagraphStyle("section",fontName="Times-Bold",fontSize=23,leading=27,textColor=INK,spaceAfter=13),
 "sub":ParagraphStyle("sub",fontName="Helvetica-Bold",fontSize=12,leading=15,textColor=TEAL,spaceBefore=9,spaceAfter=6),
 "body":ParagraphStyle("body",fontName="Helvetica",fontSize=11.2,leading=16,textColor=INK,spaceAfter=9),
 "small":ParagraphStyle("small",fontName="Helvetica",fontSize=9,leading=12,textColor=MUTED,spaceAfter=6),
 "meta":ParagraphStyle("meta",fontName="Helvetica",fontSize=10.5,leading=14,textColor=MUTED,spaceAfter=12),
 "cell":ParagraphStyle("cell",fontName="Helvetica",fontSize=9.2,leading=12,textColor=INK),
 "th":ParagraphStyle("th",fontName="Helvetica-Bold",fontSize=8.4,leading=10,textColor=colors.white)
}
WIDTH=483
def pct(x):return "N/A" if x is None else f"{100*x:.2f}%"
def num(x,n=2):return "N/A" if x is None else f"{x:.{n}f}"
def integer(x):return "N/A" if x is None else f"{int(x):,}"
def total(rows,k):return sum(r.get(k) or 0 for r in rows)
def selected(data,stage,market,case="baseline",model=None):
    rows=[r for r in data["comparison"] if r["stage"]==stage and r["market"]==market and r["case"]==case]
    return rows if model is None else next(r for r in rows if r["model"]==model)
def model_label(r):return f"{NAMES[r['market']]} / {MODELNAMES[r['model']]}"
def positive(rows):return sum(r["cumulative_return"]>0 for r in rows)
def mincov(d,market):
    a=[r["member_day_quote_coverage"] for r in d["data_quality"][market]["yearly"] if r.get("member_day_quote_coverage") is not None]
    return min(a) if a else None

class Paper:
    def __init__(self): self.story=[];self.md=[]
    def p(self,s,style="body"):
        self.story.append(Paragraph(escape(str(s)),STYLES[style]))
        self.md.append(str(s)+"\n")
    def title(self,s):self.story.append(Paragraph(escape(s),STYLES["title"]));self.md.append("# "+s+"\n")
    def h(self,s):self.story.append(Paragraph(escape(s),STYLES["section"]));self.md.append("## "+s+"\n")
    def sub(self,s):self.story.append(Paragraph(escape(s),STYLES["sub"]));self.md.append("### "+s+"\n")
    def table(self,headers,rows,widths=None):
        cells=[[Paragraph(escape(str(x)),STYLES["th"]) for x in headers]]
        cells.extend([Paragraph(escape(str(x)),STYLES["cell"]) for x in r] for r in rows)
        if widths is None:widths=[WIDTH/len(headers)]*len(headers)
        else:widths=[x*WIDTH/sum(widths) for x in widths]
        t=Table(cells,colWidths=widths,repeatRows=1,hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),INK),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#eff4f6")]),
                               ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6),
                               ("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),6),
                               ("LINEBELOW",(0,-1),(-1,-1),.5,colors.HexColor("#d7e1e6"))]))
        self.story.extend([t,Spacer(1,8)])
        def safe(x):return str(x).replace("|","\\|")
        self.md.append("\n".join(["| "+" | ".join(map(safe,headers))+" |","| "+" | ".join(["---"]*len(headers))+" |",*["| "+" | ".join(map(safe,r))+" |" for r in rows]]))
    def breakpage(self): self.story.append(PageBreak()); self.md.append("\n---\n")
    def chart(self,data,market):
        self.story.append(return_chart(data,market))
        self.story.append(Spacer(1,5))
        self.md.append(f"*Figure: {NAMES[market]} baseline holdout net portfolio paths (see the PDF and interactive dashboard).*\n")

def return_chart(d,market):
    w,h=WIDTH,133
    chart=Drawing(w,h)
    entries=[]
    for model in MODELS:
        c=d["curves"][f"holdout/{market}/baseline/{model}"]
        entries.append((model,np.asarray(c["net"])-1,c["dates"]))
    vals=np.concatenate([v for _,v,_ in entries])
    lo=min(float(vals.min()),0);hi=max(float(vals.max()),0)
    pad=max(.005,(hi-lo)*.08);lo-=pad;hi+=pad
    left,right,bottom,top=47,w-14,21,h-25
    X=lambda frac:left+frac*(right-left)
    Y=lambda v:bottom+(v-lo)/(hi-lo)*(top-bottom)
    chart.add(String(0,h-11,NAMES[market]+" | net cumulative return",fontName="Helvetica-Bold",fontSize=9.5,fillColor=INK))
    for i,model in enumerate(MODELS):
        x=235+i*80
        chart.add(Line(x,h-8,x+12,h-8,strokeColor=colors.HexColor(PALETTE[model]),strokeWidth=2))
        chart.add(String(x+16,h-11,MODELNAMES[model],fontName="Helvetica",fontSize=7.2,fillColor=INK))
    for t in np.linspace(lo,hi,4):
        yy=Y(float(t));chart.add(Line(left,yy,right,yy,strokeColor=colors.HexColor("#dce5e9"),strokeWidth=.5))
        chart.add(String(left-5,yy-3,f"{100*t:.1f}%",fontSize=8,textAnchor="end",fillColor=MUTED))
    chart.add(Line(left,Y(0),right,Y(0),strokeColor=colors.HexColor("#98aab5"),strokeWidth=.7,strokeDashArray=[3,3]))
    dates=entries[0][2]
    for f in (0,.333,.666,1):
        chart.add(String(X(f),6,dates[round(f*(len(dates)-1))][:7],fontSize=8,textAnchor="middle",fillColor=MUTED))
    for model,v,_ in entries:
        points=[]
        for i,value in enumerate(v):points.extend([X(i/max(1,len(v)-1)),Y(float(value))])
        chart.add(PolyLine(points,strokeColor=colors.HexColor(PALETTE[model]),strokeWidth=1.1,fillColor=None))
    return chart


def footer(canvas,doc):
    w,h=A4
    canvas.setStrokeColor(colors.HexColor("#d6e2e8"));canvas.line(50,h-36,w-50,h-36)
    canvas.setFillColor(MUTED);canvas.setFont("Helvetica",8)
    canvas.drawString(50,h-26,"STATISTICAL ARBITRAGE  /  RESEARCH WORKING PAPER")
    canvas.line(50,39,w-50,39);canvas.drawString(50,25,"Research simulation  |  Locked 2018-2025 study")
    canvas.drawRightString(w-50,25,f"{doc.page}")


def build_paper(d,folder:Path):
    p=Paper();hold=baseline(d,"holdout");val=baseline(d,"validation");dev=baseline(d,"development")
    primary=[r for r in d["inferences"] if r["stage"]=="holdout"]
    byhold=[r for r in d["comparison"] if r["stage"]=="holdout" and r["case"]=="by_corrected"]
    byval=[r for r in d["comparison"] if r["stage"]=="validation" and r["case"]=="by_corrected"]
    rejected=sum(bool(r["holm_reject"]) for r in primary);available=sum(bool(r["inference_available"]) for r in primary)
    losses=sum(r["cumulative_return"]<0 for r in hold)
    p.p("INDEPENDENT QUANTITATIVE RESEARCH  |  WORKING PAPER","meta")
    p.title("Statistical arbitrage under robust validation")
    p.p("Distance, cointegration and adaptive Kalman pairs trading across Indian and U.S. equities","meta")
    p.p(d["author"]+"  |  2018-2025 empirical study","meta")
    p.sub("Abstract")
    p.p("This study asks whether equity pairs can generate repeatable positive net returns after accounting for search multiplicity, transaction costs and temporal dependence. Three models share a chronology-aware portfolio ledger and reconstructed historical membership for Nifty 50 and S&P 500 equities. The design separates development (2018-2019), walk-forward validation (2020-2022) and a locked final holdout (2023-2025). Costs and model assumptions were frozen before Phase 3.")
    p.p(f"In the final holdout, {losses} of six baseline portfolios had negative cumulative net returns and {rejected} of six primary null hypotheses of nonpositive mean return were rejected after Holm adjustment ({available} with inference available). The baseline specifications closed {integer(total(hold,'closed_trades'))} pair episodes; the BY-corrected cointegration and Kalman specifications closed {integer(total(byhold,'closed_trades'))}. These outcomes are conditional on the tested models and free-data constraints, not a general proof about all forms of statistical arbitrage.")
    p.sub("Research design and headline evidence")
    p.table(["Stage","Baseline trades","Positive portfolios","Primary rejections"],[[LABELS[s],integer(total(a,"closed_trades")),f"{positive(a)} / 6","Exploratory" if s=="development" else f"{sum(bool(r['holm_reject']) for r in d['inferences'] if r['stage']==s)} / 6"] for s,a in [("development",dev),("validation",val),("holdout",hold)]],[118,120,125,132])
    p.p("Keywords: pairs trading; cointegration; Kalman filter; multiple testing; walk-forward validation; transaction costs.","small")
    p.breakpage()

    p.h("1. Data and experimental design")
    p.p("Daily adjusted-price histories and volume are obtained through Yahoo Finance via yfinance. Constituent histories are reconstructed from documented historical source records and checked against current constituent snapshots. The study uses date-specific membership and identity screens rather than intentionally assigning current members to all past dates. Residual missing delisted histories, uncertain symbol continuity and incomplete membership records can still bias returns.")
    p.table(["Universe","Currency","Benchmark proxy","Min annual quote coverage"],[["Nifty 50","INR","NIFTYBEES",pct(mincov(d,"india"))],["S&P 500","USD","SPY",pct(mincov(d,"usa"))]],[112,72,136,175])
    repair=d["data_quality"]["india"].get("repair_date")
    p.p("The calendar is inferred from reference index sessions, not an independently complete exchange calendar. Adjusted ETF proxies are not official total-return indices. "+(f"An NSE BhavCopy repair was documented for {repair}. " if repair else "")+"Coverage is the minimum annual quoted member-day fraction from the historical-membership audits, not proof of complete historical data.")
    p.sub("Chronological separation")
    p.table(["Research stage","India folds","USA folds","Use"],[[LABELS[s],d["stages"][s]["india"]["folds"],d["stages"][s]["usa"]["folds"],{"development":"Integration and exploration","validation":"Prespecified stress cases","holdout":"Final one-attempt evaluation"}[s]] for s in ("development","validation","holdout")],[110,75,75,235])
    p.p("Each stage starts at fresh local-currency capital; returns are not a single eight-year compounded investment. Formation uses 252 closes, and nominal test blocks contain 63 sessions. Membership and median notional screens apply at formation. Rolling refits can use earlier sessions of the same evaluation period, but the protocol does not choose parameters using holdout outcomes.")
    p.p("Price panels were authenticated against the Phase 1 audit. Stage 3 files were frozen before smoke validation; the lock binds validation evidence to the holdout attempt. Prefix replay removes later sessions and checks earlier ledger/order results within numerical tolerance. This is a limited leakage audit, not an independent proof of correctness.")
    p.breakpage()

    p.h("2. Strategy and execution methodology")
    p.sub("Formation and spread models")
    p.p("Distance selection follows the normalized-price matching idea in Gatev, Goetzmann and Rouwenhorst (2006) [1]. Eligible pairs are ranked by the sum of squared differences of prices normalized to the first formation close. The distance model trades normalized-price spread deviations with unit dollar hedging.")
    p.p("The static cointegration model first screens log prices for I(1) behavior using fixed-lag ADF tests, then applies Engle-Granger testing [2] to the distance-ranked candidate pool (up to 300). Raw p-value must be below .05 with a bounded positive OLS hedge coefficient. A maximum of five disjoint pairs is selected. The Kalman specification uses the same selected pairs, with a random-walk intercept and hedge coefficient, training calibration and pre-update innovations [3].")
    r=d["research"];q=d["portfolio"]
    p.table(["Parameter","Fixed baseline"],[["Formation / test","252 closes / 63 sessions"],["Signal history / entry","60 prior observations / 2 <= |z| < 4"],["Exit / adverse stop / max holding","|z| crosses toward 0.25 / 4 / 30 sessions"],["Pair slots / candidate tests","5 disjoint / 300 maximum"],["Gross target / order ceiling","0.95x / 1.00x pretrade NAV"],["Starting capital","1,000,000 local currency units"],["One-way cost / borrow / funding","15 bps / 100 annual bps / 500 annual bps"]],[213,282])
    p.sub("Causality and ledger")
    p.p("Signals use the prior residual window before adding the current observation. A close signal leads to the next valid common adjusted open, not a same-close execution. The ledger tracks cash, marked holdings, paired exits, transaction fees, short carrying costs and negative cash financing. No fill is invented when either quote is unavailable. Missing closing marks are carried for accounting only and reported.")
    p.p("The hedged notional ratio approximates a log-price coefficient in dollar exposure units. Portfolio gross marked exposure can drift above the order ceiling and net exposure need not be zero. Borrow availability, market impact, dividends implicit in adjusted prices, funding terms and exact actual execution are not verified.")
    p.breakpage()

    p.h("3. Development and validation")
    p.p("Development results are exploratory and were not optimized into the final configuration. The same engine and frozen baseline assumptions were used in both markets. Gross cost-addback returns add daily costs to the realized return stream; they are not separately simulated zero-cost portfolios.")
    p.table(["Market / model","Dev gross*","Dev net","Val net","Val Sharpe","Val drawdown"],[[model_label(v),pct(selected(d,"development",v["market"],model=v["model"])["gross_addback_return"]),pct(selected(d,"development",v["market"],model=v["model"])["cumulative_return"]),pct(v["cumulative_return"]),num(v["sharpe"]),pct(v["max_drawdown"])] for v in val],[146,69,69,69,66,76])
    p.p("*Gross is same-trade cost addback. Net return and drawdown are compounded-period path statistics; Sharpe is annualized with assumed zero risk-free rate.","small")
    p.sub("Cost sensitivity: actual reruns")
    p.table(["Market / model","5 bps","15 bps","30 bps","60 bps"],[[model_label(v)]+[pct(selected(d,"validation",v["market"],case,v["model"])["cumulative_return"]) for case in ("cost_5bps","baseline","cost_30bps","cost_60bps")] for v in val],[170,81,81,81,82])
    positives=[positive([r for r in d["comparison"] if r["stage"]=="validation" and r["case"]==c]) for c in ("cost_5bps","baseline","cost_30bps","cost_60bps")]
    p.p(f"Positive-return portfolios at 5, 15, 30 and 60 bps were {positives[0]}, {positives[1]}, {positives[2]} and {positives[3]} of six, respectively. The cost comparison changes actual traded cash and future sizing, so it is distinct from the gross diagnostic. High annual borrowing costs and fixed parameter/risk variations are retained even where they perform worse.")
    p.breakpage()

    p.h("4. Robustness and multiplicity")
    p.p("Validation includes one-factor reruns at entry z=1.5 and 2.5, history lengths 40 and 90, annual borrowing cost 500 bps, and three fixed-seed matched universes with a maximum of 40 stocks per fold. These comparisons probe sensitivity to assumption changes and search breadth; they do not select a winner or support an additional primary hypothesis.")
    stress=["entry_z_1.5","entry_z_2.5","z_window_40","z_window_90","high_borrow","matched_1049","matched_2053","matched_3079"]
    p.table(["Market / model","Baseline","Parameter min/max*","Matched min/max"],[[model_label(v),pct(v["cumulative_return"]),f"{pct(min(selected(d,'validation',v['market'],c,v['model'])['cumulative_return'] for c in stress[:5]))} / {pct(max(selected(d,'validation',v['market'],c,v['model'])['cumulative_return'] for c in stress[:5]))}",f"{pct(min(selected(d,'validation',v['market'],c,v['model'])['cumulative_return'] for c in stress[5:]))} / {pct(max(selected(d,'validation',v['market'],c,v['model'])['cumulative_return'] for c in stress[5:]))}"] for v in val],[135,75,145,140])
    p.p("*Entry, z-window and borrow cases, not transaction cost reruns. Ranges are descriptive, not uncertainty intervals.","small")
    p.sub("Pair-level false discovery control")
    p.p("The additional BY specification [4] adjusts the formation cointegration p-values at 5% across all eligible pairs, including those omitted by the distance or I(1) screens (assigned p=1). This is a conservative diagnostic for dependence under valid marginal tests; selection effects, structural breaks and finite-sample test validity remain limitations. The adjustment is per formation and market, not across every fold of the entire study.")
    p.table(["Stage / market","Raw selected*","BY selected*","Raw trades*","BY trades*"],[[f"{LABELS[s]} / {NAMES[m]}",integer(total([r for r in selected(d,s,m) if r["model"]!="distance"],"selected_pairs")),integer(total(selected(d,s,m,"by_corrected"),"selected_pairs")),integer(total([r for r in selected(d,s,m) if r["model"]!="distance"],"closed_trades")),integer(total(selected(d,s,m,"by_corrected"),"closed_trades"))] for s in ("validation","holdout") for m in MARKETS],[157,85,85,84,84])
    p.p("*Cointegration and Kalman model instances summed: a shared selected pair can be counted twice. No trading and zero NAV return do not establish successful trading performance.","small")
    p.breakpage()

    p.h("5. Locked final holdout results")
    p.table(["Market / model","Net return","Sharpe","Max drawdown","Trades"],[[model_label(r),pct(r["cumulative_return"]),num(r["sharpe"]),pct(r["max_drawdown"]),integer(r["closed_trades"])] for r in hold],[162,82,70,99,82])
    p.chart(d,"india");p.chart(d,"usa")
    p.p("Figures 1-2. Each line is the original locked daily net NAV rebased to a return from initial capital. The two markets use different local currencies. The BY-corrected variants are reported separately rather than silently combined with baseline paths.","small")
    p.breakpage()

    p.h("6. Inference, limitations and conclusion")
    p.sub("Primary hypothesis family")
    p.p("We use the circular block resampling approach [5] with 4,000 replications, 20-session primary blocks and 60-session sensitivity blocks. Resampling synchronized within-market daily net returns preserves local serial dependence imperfectly; it does not rerun selection or re-estimate underlying prices. Annualized arithmetic mean and Sharpe intervals are marginal percentile intervals. A null-centered one-sided mean-return test asks whether expected daily net return exceeds zero; Holm [6] adjusts the six baseline tests per stage.")
    p.table(["Market / model","Ann. mean","95% mean CI","Holm p","Available / reject"],[[model_label(x),pct(x["annualized_arithmetic_mean"]),f"{pct(x['mean_ci_low'])} to {pct(x['mean_ci_high'])}",num(x["holm_p"],3),("Yes" if x["inference_available"] else "No")+" / "+("Yes" if x["holm_reject"] else "No")] for x in primary],[147,78,133,61,76])
    unavailable=[LABELS[x["stage"]]+" / "+model_label(x) for x in d["inferences"] if not x["inference_available"]]
    p.p("Unavailable inference: "+(", ".join(unavailable)+". Unavailable tests are assigned p=1 for family correction." if unavailable else "none in the primary validation and holdout families.")+" Lack of rejection is not proof that the null is true or that profitable strategies cannot exist.","small")
    p.sub("Interpretation and limitations")
    p.p(f"The locked holdout had {rejected} of six adjusted rejections for positive mean returns and {losses} negative baseline returns. The study's conditional evidence does not support declaring a general tradable advantage on the basis of an apparently attractive gross return or an isolated prespecified sensitivity case.")
    p.p("Free-source coverage, reverse reconstruction of constituents, omitted delisted data, proxy calendars and adjusted-price execution can bias results. Short borrow and costs are modeled rather than observed; no capacity or live-feasibility claim follows. Sparse trades and short periods limit statistical power. Prior-benchmark regimes, ex-post quote coverage and a stale-mark haircut are descriptive diagnostics, not independent executable strategies.")
    p.breakpage()

    p.h("7. Reproducibility and references")
    p.p("The companion offline dashboard and CSV exports contain all baseline and prespecified sensitivity summaries, the final corrected hypotheses, and aggregate daily portfolio paths. The original Phase 1-3 code, outputs and locked protocol are not modified by publication. Underlying vendor-price data and individual trade logs are not redistributed in this publication bundle.")
    p.table(["Evidence","SHA-256 prefix (full hash in release manifest)"],[["Study protocol",d["provenance"]["study_manifest_sha256"][:32]],["Validation summary",d["provenance"]["validation_summary_sha256"][:32]],["Holdout lock",d["provenance"]["holdout_lock_sha256"][:32]],["Holdout summary",d["provenance"]["holdout_summary_sha256"][:32]]],[148,347])
    p.p("Reproduce publication with python run_phase4.py using the existing, completed study and matching frozen environment. Never repeat the final holdout to improve a result. See research/phase2_protocol.md and research/phase3_protocol.md for exact implementation settings.","small")
    p.sub("References")
    refs=[
    "[1] Gatev, E., Goetzmann, W. N., & Rouwenhorst, K. G. (2006). Pairs trading: Performance of a relative-value arbitrage rule. Review of Financial Studies, 19(3), 797-827. doi:10.1093/rfs/hhj020.",
    "[2] Engle, R. F., & Granger, C. W. J. (1987). Co-integration and error correction: Representation, estimation, and testing. Econometrica, 55(2), 251-276.",
    "[3] Kalman, R. E. (1960). A new approach to linear filtering and prediction problems. Journal of Basic Engineering, 82(1), 35-45. doi:10.1115/1.3662552.",
    "[4] Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate in multiple testing under dependency. Annals of Statistics, 29(4), 1165-1188. doi:10.1214/aos/1013699998.",
    "[5] Politis, D. N., & Romano, J. P. (1992). A circular block-resampling procedure for stationary data. In Exploring the Limits of Bootstrap (pp. 263-270). Wiley.",
    "[6] Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian Journal of Statistics, 6(2), 65-70."
    ]
    for ref in refs:p.p(ref,"small")
    p.p("Independent working paper; not peer reviewed. Methods and results are for research demonstration, not a recommendation to trade.","small")
    doc=SimpleDocTemplate(str(folder/"research_paper.pdf"),pagesize=A4,leftMargin=50,rightMargin=50,topMargin=53,bottomMargin=53,title=d["title"],author=d["author"])
    doc.build(p.story,onFirstPage=footer,onLaterPages=footer)
    (folder/"research_paper.md").write_text("\n\n".join(p.md)+"\n",encoding="utf-8")
