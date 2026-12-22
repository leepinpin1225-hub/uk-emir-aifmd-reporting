"""Lab 09: UK EMIR Refit pre-submission checks, pairing and matching, and AIFMD Annex IV leverage (as of 22 Dec 2026).

1. Field validation   LEI (ISO 17442 check digits), UTI (starts with the generating LEI, <= 52 upper-case alphanumerics),
                      UPI format, notional > 0, ISO currency, effective <= expiration
2. Timeliness         a new trade must be reported by the end of the working day after execution (UK EMIR Art. 9)
3. Lifecycle          duplicate NEWT, MODI/VALU with no NEWT, reports after TERM; cascades linked to their root cause
4. Valuations         one VALU per live trade per working day
5. Pairing/matching   our report vs the dealer's: same UTI, opposite side, same notional, currency, UPI, dates, price
6. AIFMD leverage     gross method (no netting, cash excluded) and commitment method (netting and hedging allowed)
Run from the project folder:  python 09_Reg_Python_Project_Code/reporting_checks.py
"""
import datetime as dt, json, os, re, sys
import pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from common import UK_HOLIDAYS, add_bd, lei_valid

AS_OF = dt.date(2026, 12, 22)
D, OUT = f"{HERE}/data", f"{HERE}/outputs"
OWNER = {"LEI_INVALID": "Static data", "UPI_FORMAT": "Static data", "UTI_FORMAT": "Reporting operations",
         "LATE": "Reporting operations", "DUPLICATE_NEWT": "Reporting operations", "NO_NEWT": "Reporting operations",
         "AFTER_TERM": "Reporting operations", "DATE_ORDER": "Front Office booking", "NOTIONAL": "Front Office booking",
         "CURRENCY": "Front Office booking", "VALUATION_MISSING": "Valuation / reporting", "UNPAIRED": "Counterparty",
         "MISMATCH_NOTIONAL": "Front Office / Counterparty", "MISMATCH_SIDE": "Front Office / Counterparty"}

def load():
    r = pd.read_csv(f"{D}/our_reports.csv", parse_dates=["reporting_ts", "execution_ts"])
    for c in ["event_date", "effective_date", "expiration_date"]: r[c] = pd.to_datetime(r[c]).dt.date
    o = pd.read_csv(f"{D}/counterparty_reports.csv")
    for c in ["execution_date", "effective_date", "expiration_date"]: o[c] = pd.to_datetime(o[c]).dt.date
    ccy = set(pd.read_csv(f"{D}/currencies.csv").currency)
    return r, o, ccy

def field_checks(r, ccy):
    out = []
    for x in r.itertuples():
        def add(c, d): out.append(dict(report_id=x.report_id, uti=x.uti, action_type=x.action_type, check=c, detail=d))
        for f in ["reporting_cpty_lei", "other_cpty_lei"]:
            if not lei_valid(getattr(x, f)): add("LEI_INVALID", f"{f} {getattr(x, f)} fails ISO 17442 check digits")
        if not (re.fullmatch(r"[A-Z0-9]{21,52}", str(x.uti)) and str(x.uti)[:20] == x.reporting_cpty_lei):
            add("UTI_FORMAT", f"{x.uti} must start with {x.reporting_cpty_lei} and use only A-Z, 0-9")
        if not re.fullmatch(r"QZ[A-Z0-9]{10}", str(x.upi)): add("UPI_FORMAT", f"{x.upi} is not a 12-character UPI")
        if x.notional <= 0: add("NOTIONAL", f"notional {x.notional}")
        if x.currency not in ccy: add("CURRENCY", f"{x.currency} is not an ISO 4217 code in use")
        if x.expiration_date < x.effective_date: add("DATE_ORDER", f"expiration {x.expiration_date} before effective {x.effective_date}")
    return pd.DataFrame(out)

def timeliness(r):
    n = r[r.action_type == "NEWT"]
    late = [(x.report_id, x.uti, "NEWT", "LATE", f"executed {x.execution_ts.date()}, deadline {add_bd(x.execution_ts.date(), 1, UK_HOLIDAYS)}, reported {x.reporting_ts.date()}")
            for x in n.itertuples() if x.reporting_ts.date() > add_bd(x.execution_ts.date(), 1, UK_HOLIDAYS)]
    return pd.DataFrame(late, columns=["report_id", "uti", "action_type", "check", "detail"])

def lifecycle(r, bad_newt):
    """Root-cause lifecycle errors, plus 'cascade' rejections caused by a NEWT that failed or came late."""
    out = []
    newt = r[r.action_type == "NEWT"].sort_values("reporting_ts")
    for x in newt[newt.duplicated("uti")].itertuples():
        out.append((x.report_id, x.uti, "NEWT", "DUPLICATE_NEWT", "second NEWT for the same UTI", "own"))
    first_newt = newt.drop_duplicates("uti").set_index("uti")
    # a trade is the same trade if fund, dealer, execution time and UPI agree: links a VALU to a NEWT sent under a bad UTI
    k = ["reporting_cpty_lei", "execution_ts", "upi"]
    newt_by_trade = newt.drop_duplicates(k).set_index(k)
    for x in r[r.action_type != "NEWT"].itertuples():
        if x.uti in first_newt.index:
            nw = first_newt.loc[x.uti]
            if nw.report_id in bad_newt:
                out.append((x.report_id, x.uti, x.action_type, "CASCADE", f"NEWT {nw.report_id} was rejected", nw.report_id))
            elif x.reporting_ts < nw.reporting_ts:
                out.append((x.report_id, x.uti, x.action_type, "CASCADE", f"sent before NEWT {nw.report_id}", nw.report_id))
            continue
        try:
            nw = newt_by_trade.loc[(x.reporting_cpty_lei, x.execution_ts, x.upi)]
            out.append((x.report_id, x.uti, x.action_type, "CASCADE", f"NEWT {nw.report_id} was sent under another UTI", nw.report_id))
        except KeyError:
            out.append((x.report_id, x.uti, x.action_type, "NO_NEWT", f"{x.action_type} for a UTI never reported as new", "own"))
    terms = r[r.action_type == "TERM"].set_index("uti").event_date
    for x in r[r.uti.isin(terms.index) & (r.action_type == "VALU")].itertuples():
        if x.event_date > terms[x.uti]:
            out.append((x.report_id, x.uti, "VALU", "AFTER_TERM", f"valuation for {x.event_date} after TERM on {terms[x.uti]}", "own"))
    return pd.DataFrame(out, columns=["report_id", "uti", "action_type", "check", "detail", "linked_to"])

def missing_valuations(r, bad_newt):
    out = []
    terms = r[r.action_type == "TERM"].set_index("uti").event_date
    have = set(zip(r[r.action_type.isin(["VALU", "TERM"])].uti, r[r.action_type.isin(["VALU", "TERM"])].event_date))
    for x in r[(r.action_type == "NEWT") & (~r.report_id.isin(bad_newt))].drop_duplicates("uti").itertuples():
        d = add_bd(x.execution_ts.date(), 1, UK_HOLIDAYS)
        end = min(terms.get(x.uti, dt.date(2026, 12, 21)), dt.date(2026, 12, 21))
        while d <= end:
            if (x.uti, d) not in have:
                out.append((f"{x.uti}|{d}", x.uti, "VALU", "VALUATION_MISSING", f"no valuation for {d}"))
            d = add_bd(d, 1, UK_HOLIDAYS)
    return pd.DataFrame(out, columns=["report_id", "uti", "action_type", "check", "detail"])

def pair_match(r, o, bad_newt):
    ours = r[(r.action_type == "NEWT") & (~r.report_id.isin(bad_newt))].drop_duplicates("uti")
    m = ours.merge(o, on="uti", how="left", suffixes=("", "_cp"), indicator="src")
    out = []
    for x in m.itertuples():
        if x.src == "left_only":
            out.append((x.uti, x.uti, "NEWT", "UNPAIRED", "no dealer report with this UTI")); continue
        if x.cpty_side == x.cpty_side_cp: out.append((x.uti, x.uti, "NEWT", "MISMATCH_SIDE", f"both sides {x.cpty_side}"))
        if x.notional != x.notional_cp: out.append((x.uti, x.uti, "NEWT", "MISMATCH_NOTIONAL", f"ours {x.notional:,.0f} / theirs {x.notional_cp:,.0f}"))
        for f in ["currency", "upi", "expiration_date", "effective_date"]:
            if getattr(x, f) != getattr(x, f + "_cp"): out.append((x.uti, x.uti, "NEWT", f"MISMATCH_{f.upper()}", f"ours {getattr(x, f)} / theirs {getattr(x, f + '_cp')}"))
        if abs(x.price - x.price_cp) > 1e-4: out.append((x.uti, x.uti, "NEWT", "MISMATCH_PRICE", f"ours {x.price} / theirs {x.price_cp}"))
    return pd.DataFrame(out, columns=["report_id", "uti", "action_type", "check", "detail"]), len(ours)

def aifmd_leverage():
    p = pd.read_csv(f"{D}/aifmd_positions.csv"); nav = pd.read_csv(f"{D}/aifmd_nav.csv").set_index("fund").nav_gbp_m
    rows = []
    for f, g in p.groupby("fund"):
        nc = g[g.is_cash == 0]
        gross = nc.exposure_gbp_m.abs().sum()                                  # gross: no netting, cash excluded
        commit = nc.groupby("hedge_group").exposure_gbp_m.sum().abs().sum()    # commitment: net within each hedge set
        rows.append(dict(fund=f, nav_gbp_m=nav[f], gross_exposure=gross, commitment_exposure=commit,
                         gross_leverage_pct=round(gross / nav[f] * 100), commitment_leverage_pct=round(commit / nav[f] * 100)))
    return pd.DataFrame(rows)

def main():
    r, o, ccy = load()
    f = field_checks(r, ccy); t = timeliness(r)
    bad_newt = set(f[f.action_type == "NEWT"].report_id)
    late_newt = set(t.report_id)
    lc = lifecycle(r, bad_newt)
    mv = missing_valuations(r, bad_newt)
    pm, paired_base = pair_match(r, o, bad_newt | set(lc[lc.check == "DUPLICATE_NEWT"].report_id))
    own = pd.concat([f, t, lc[lc.linked_to == "own"].drop(columns="linked_to"), mv, pm], ignore_index=True)
    own["owner"] = own.check.map(OWNER).fillna("Reporting operations")
    # AFTER_TERM is one root cause per trade, however many reports
    own["ref"] = [u if c in ("AFTER_TERM", "UNPAIRED", "MISMATCH_NOTIONAL", "MISMATCH_SIDE") else rid for rid, u, c in zip(own.report_id, own.uti, own.check)]
    roots = own.drop_duplicates(["ref", "check"])
    key = pd.read_csv(f"{D}/answer_key.csv")
    found, planted = set(zip(roots.ref, roots.check)), set(zip(key.ref, key.check))
    cascade = lc[lc.check == "CASCADE"]
    lev = aifmd_leverage()
    os.makedirs(OUT, exist_ok=True)
    roots.to_csv(f"{OUT}/root_causes.csv", index=False); cascade.to_csv(f"{OUT}/cascade_rejections.csv", index=False)
    lev.to_csv(f"{OUT}/aifmd_leverage.csv", index=False)
    summ = dict(as_of=str(AS_OF), reports_submitted=len(r), new_trades=int((r.action_type == "NEWT").sum()),
                root_causes=len(roots), planted=len(planted), caught=len(found & planted), false_positives=len(found - planted),
                cascade_rejections=len(cascade), reports_rejected_or_at_risk=len(set(own.report_id) | set(cascade.report_id)),
                on_time_newt=f"{int((r.action_type == 'NEWT').sum()) - len(late_newt)}/{int((r.action_type == 'NEWT').sum())}",
                paired=f"{paired_base - int((pm.check == 'UNPAIRED').sum())}/{paired_base}",
                matched=f"{paired_base - pm.uti.nunique()}/{paired_base}",
                root_causes_by_owner=roots.owner.value_counts().to_dict(),
                aifmd=lev.set_index("fund")[["gross_leverage_pct", "commitment_leverage_pct"]].to_dict("index"))
    json.dump(summ, open(f"{OUT}/summary.json", "w"), indent=2)
    print(json.dumps(summ, indent=2)); print(roots[["ref", "check", "owner", "detail"]].to_string()); print(cascade.check.groupby(cascade.linked_to).size()); print(lev)
    print("missed:", planted - found, "extra:", found - planted)

if __name__ == "__main__":
    main()
