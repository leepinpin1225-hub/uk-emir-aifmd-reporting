"""Builds the practice data for lab 09: UK EMIR Refit trade reports and an AIFMD Annex IV leverage file.

The RULES are real (UK EMIR Refit, live 30 September 2024: ISO 20022 XML, 204 fields, LEI, UTI, UPI,
reporting by the working day after the event, daily valuations; AIFMD gross and commitment leverage).
The DATA are FICTIONAL: a UK investment manager reports OTC derivatives for three funds it manages.
LEIs are synthetic but carry valid ISO 17442 check digits. 14 issues are planted (data/answer_key.csv).
Run from the project folder:  python 09_Reg_Python_Project_Code/generate_data.py
"""
import datetime as dt, os, sys, random
import pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from common import UK_HOLIDAYS, add_bd, lei_check_digits

D = f"{HERE}/data"; os.makedirs(D, exist_ok=True)
rng = random.Random(23)

def lei(tag):
    b = ("9999" + tag).upper().ljust(18, "0")[:18]
    return b + lei_check_digits(b)

entities = pd.DataFrame([
    ("F1", "Thameside Macro Fund", "fund", lei("00THAMESIDEF1")),
    ("F2", "Thameside Equity L/S Fund", "fund", lei("00THAMESIDEF2")),
    ("F3", "Thameside Rates Fund", "fund", lei("00THAMESIDEF3")),
    ("B1", "Ludgate Bank plc", "dealer", lei("00LUDGATEBK01")),
    ("B2", "Cannon Street Securities Ltd", "dealer", lei("00CANNONST002")),
    ("B3", "Paternoster Markets SA", "dealer", lei("00PATERNOST03")),
], columns=["entity_id", "name", "role", "lei"])
entities.to_csv(f"{D}/entities.csv", index=False)
L = entities.set_index("entity_id").lei

products = [  # asset class, contract type, UPI (synthetic, DSB-style: 12 characters starting QZ), currency, notional range
    ("IR", "SWAP", "QZ00IRSGBP01", "GBP", (10, 100)), ("IR", "SWAP", "QZ00IRSEUR02", "EUR", (10, 80)),
    ("CU", "FWRD", "QZ00FXFWD003", "USD", (5, 50)), ("EQ", "SWAP", "QZ00EQTRS004", "GBP", (2, 20)),
    ("CO", "SWAP", "QZ00COMSW005", "USD", (1, 10)),
]
fund_products = {"F1": [0, 1, 2, 4], "F2": [3, 2], "F3": [0, 1]}

# ---- trades executed 7-18 Dec 2026, each with a NEWT, daily VALU, some MODI / TERM ----
days = [d for d in (dt.date(2026, 12, 7) + dt.timedelta(n) for n in range(12)) if d.weekday() < 5]
trades, reports, other_side = [], [], []
rid = 0
def rep(**k):
    global rid; rid += 1
    reports.append(dict(report_id=f"R{rid:04d}", **k))
for i in range(30):
    fund = ["F1", "F2", "F3"][i % 3]
    ac, ct, upi, ccy, (lo, hi) = products[rng.choice(fund_products[fund])]
    dealer = rng.choice(["B1", "B2", "B3"])
    ex = rng.choice(days[:-1])
    ex_ts = dt.datetime.combine(ex, dt.time(rng.randint(8, 16), rng.randint(0, 59)))
    tenor = {"SWAP": rng.choice([2, 5, 10]) * 365, "FWRD": rng.choice([30, 90, 180])}[ct]
    eff = add_bd(ex, 2, UK_HOLIDAYS)
    t = dict(uti=L[fund] + f"TSM{ex:%y%m%d}{i:04d}", fund=fund, dealer=dealer, asset_class=ac, contract_type=ct, upi=upi,
             side=rng.choice(["BYER", "SLLR"]), notional=rng.randint(lo, hi) * 1_000_000, currency=ccy,
             execution_ts=ex_ts, effective_date=eff, expiration_date=eff + dt.timedelta(days=tenor),
             price=round(rng.uniform(2.5, 4.5), 4) if ac == "IR" else round(rng.uniform(0.8, 1.4), 4) if ac == "CU" else round(rng.uniform(50, 120), 2))
    trades.append(t)
    lag = rng.choice([0, 0, 0, 1])
    rep(uti=t["uti"], action_type="NEWT", event_date=ex, reporting_ts=dt.datetime.combine(add_bd(ex, lag, UK_HOLIDAYS), dt.time(18, rng.randint(0, 59))),
        reporting_cpty_lei=L[fund], other_cpty_lei=L[dealer], cpty_side=t["side"], asset_class=ac, contract_type=ct, upi=upi,
        notional=t["notional"], currency=ccy, execution_ts=ex_ts, effective_date=eff, expiration_date=t["expiration_date"],
        price=t["price"], valuation_amount=None)
    d = add_bd(ex, 1, UK_HOLIDAYS)
    while d <= dt.date(2026, 12, 21):
        rep(uti=t["uti"], action_type="VALU", event_date=d,
            reporting_ts=dt.datetime.combine(d, dt.time(19, 0)), reporting_cpty_lei=L[fund], other_cpty_lei=L[dealer],
            cpty_side=t["side"], asset_class=ac, contract_type=ct, upi=upi, notional=t["notional"], currency=ccy,
            execution_ts=ex_ts, effective_date=eff, expiration_date=t["expiration_date"], price=t["price"],
            valuation_amount=round(t["notional"] * rng.uniform(-0.02, 0.02), 2))
        d = add_bd(d, 1, UK_HOLIDAYS)
    # the dealer's own report of the same trade (for pairing and matching)
    other_side.append(dict(uti=t["uti"], reporting_cpty_lei=L[dealer], other_cpty_lei=L[fund],
                           cpty_side="SLLR" if t["side"] == "BYER" else "BYER", upi=upi, notional=t["notional"], currency=ccy,
                           execution_date=ex, effective_date=eff, expiration_date=t["expiration_date"], price=t["price"]))
R = pd.DataFrame(reports); O = pd.DataFrame(other_side)

# ---- plant 14 issues -------------------------------------------------------------------
key = []
def k(rid_or_uti, check, cause, owner): key.append(dict(ref=rid_or_uti, check=check, root_cause=cause, owner=owner))
newt = R[R.action_type == "NEWT"].reset_index()
def setr(n, col, val): R.at[newt.loc[n, "index"], col] = val
setr(0, "other_cpty_lei", L["B1"][:-2] + "00"); k(newt.loc[0, "report_id"], "LEI_INVALID", "Other counterparty LEI keyed with wrong check digits", "Static data")
setr(1, "uti", "TSM-" + newt.loc[1, "uti"][-10:]); k(newt.loc[1, "report_id"], "UTI_FORMAT", "UTI does not start with the generating entity's LEI and has a hyphen", "Reporting operations")
setr(2, "upi", "IRSGBP01"); k(newt.loc[2, "report_id"], "UPI_FORMAT", "UPI missing: internal product code sent instead", "Static data")
setr(3, "reporting_ts", dt.datetime.combine(add_bd(newt.loc[3, "event_date"], 3, UK_HOLIDAYS), dt.time(10, 5)))
k(newt.loc[3, "report_id"], "LATE", "New trade reported 3 working days after execution (deadline T+1)", "Reporting operations")
setr(4, "expiration_date", newt.loc[4, "effective_date"] - dt.timedelta(days=30)); k(newt.loc[4, "report_id"], "DATE_ORDER", "Expiration date before effective date", "Front Office booking")
setr(5, "notional", 0); k(newt.loc[5, "report_id"], "NOTIONAL", "Notional reported as zero", "Front Office booking")
setr(6, "currency", "GPB"); k(newt.loc[6, "report_id"], "CURRENCY", "Currency code typo (GPB)", "Front Office booking")
# lifecycle: duplicate NEWT, a MODI on an unknown UTI, a VALU after TERM
dupe = R.loc[newt.loc[7, "index"]].copy(); rid += 1; dupe["report_id"] = f"R{rid:04d}"
dupe["reporting_ts"] = dupe["reporting_ts"] + dt.timedelta(hours=1); R = pd.concat([R, dupe.to_frame().T], ignore_index=True)
k(dupe["report_id"], "DUPLICATE_NEWT", "Same new trade submitted twice", "Reporting operations")
rid += 1; ghost = R.loc[newt.loc[8, "index"]].copy(); ghost["report_id"] = f"R{rid:04d}"; ghost["action_type"] = "MODI"
ghost["uti"] = ghost["reporting_cpty_lei"] + "TSM261210GHOST"; ghost["event_date"] = dt.date(2026, 12, 14)
ghost["execution_ts"] = dt.datetime(2026, 12, 10, 9, 15)
ghost["reporting_ts"] = dt.datetime(2026, 12, 14, 17, 0); R = pd.concat([R, ghost.to_frame().T], ignore_index=True)
k(ghost["report_id"], "NO_NEWT", "Modification sent for a UTI that was never reported as new", "Reporting operations")
term_uti = newt.loc[9, "uti"]; tr = R[(R.uti == term_uti) & (R.action_type == "VALU")].index
R.at[tr[0], "action_type"] = "TERM"; R.at[tr[0], "valuation_amount"] = None
term_day = R.at[tr[0], "event_date"]
later = R[(R.uti == term_uti) & (R.action_type == "VALU") & (R.event_date > term_day)]
first_after = later.sort_values("event_date").iloc[0]["report_id"] if len(later) else None
if first_after: k(term_uti, "AFTER_TERM", f"{len(later)} valuation report(s) still sent after the trade was terminated", "Reporting operations")
# missing valuations: drop two days of VALU for one live trade
miss_uti = newt.loc[10, "uti"]
mv = R[(R.uti == miss_uti) & (R.action_type == "VALU")].sort_values("event_date").index[:2]
for ix in mv: k(miss_uti + "|" + str(R.at[ix, "event_date"]), "VALUATION_MISSING", "Daily valuation not reported", "Valuation / reporting")
R = R.drop(mv)
# pairing and matching breaks with the dealer's report
O = O[O.uti != newt.loc[11, "uti"]]; k(newt.loc[11, "uti"], "UNPAIRED", "Dealer has not reported the trade (or used another UTI)", "Counterparty")
oi = O.index[O.uti == newt.loc[12, "uti"]][0]; O.at[oi, "notional"] = O.at[oi, "notional"] + 1_000_000
k(newt.loc[12, "uti"], "MISMATCH_NOTIONAL", "Notional differs from the dealer's report by 1m", "Front Office / Counterparty")
oi = O.index[O.uti == newt.loc[13, "uti"]][0]; O.at[oi, "cpty_side"] = newt.loc[13, "cpty_side"]
k(newt.loc[13, "uti"], "MISMATCH_SIDE", "Both sides report the same direction", "Front Office / Counterparty")

R = R.sort_values(["reporting_ts", "report_id"]).reset_index(drop=True)
R.to_csv(f"{D}/our_reports.csv", index=False); O.to_csv(f"{D}/counterparty_reports.csv", index=False)
pd.DataFrame(key).to_csv(f"{D}/answer_key.csv", index=False)
pd.DataFrame(sorted(UK_HOLIDAYS), columns=["holiday"]).to_csv(f"{D}/uk_bank_holidays.csv", index=False)
pd.DataFrame([("GBP",), ("EUR",), ("USD",), ("JPY",), ("CHF",)], columns=["currency"]).to_csv(f"{D}/currencies.csv", index=False)

# ---- AIFMD Annex IV: positions of two funds on 18 Dec 2026, base currency GBP, values in GBP m ----
pos = pd.DataFrame([
    # fund, position, instrument, underlying, exposure_gbp_m (signed equivalent underlying position), hedge_group, is_cash
    ("F2", "P01", "UK equities (long book)", "FTSE 100 stocks held", 210.0, "EQ_UK_LONG", 0),
    ("F2", "P02", "UK equities (short via TRS, different stocks)", "FTSE 250 stocks shorted", -150.0, "EQ_UK_SHORT", 0),
    ("F2", "P03", "FTSE 100 index future (hedges the long book)", "FTSE 100 stocks held", -40.0, "EQ_UK_LONG", 0),
    ("F2", "P04", "US equities (long book)", "S&P 500 basket", 60.0, "EQ_US", 0),
    ("F2", "P05", "GBP/USD forward (hedges US book)", "USD", -58.0, "FX_USD", 0),
    ("F2", "P06", "US equities FX exposure", "USD", 60.0, "FX_USD", 0),
    ("F2", "P07", "Cash at bank (GBP)", "cash", 35.0, "CASH", 1),
    ("F1", "P11", "UK gilt futures (long)", "UK 10y gilt", 320.0, "RATES_GBP", 0),
    ("F1", "P12", "GBP interest rate swaps (pay fixed)", "UK 10y gilt", -180.0, "RATES_GBP", 0),
    ("F1", "P13", "EUR interest rate swaps (receive fixed)", "Bund 10y", 140.0, "RATES_EUR", 0),
    ("F1", "P14", "EUR/GBP forwards", "EUR", 90.0, "FX_EUR", 0),
    ("F1", "P15", "Copper swaps", "Copper", 25.0, "CO_CU", 0),
    ("F1", "P16", "Cash and T-bills (GBP)", "cash", 120.0, "CASH", 1),
], columns=["fund", "position_id", "instrument", "underlying", "exposure_gbp_m", "hedge_group", "is_cash"])
pos.to_csv(f"{D}/aifmd_positions.csv", index=False)
pd.DataFrame([("F1", 180.0), ("F2", 150.0)], columns=["fund", "nav_gbp_m"]).to_csv(f"{D}/aifmd_nav.csv", index=False)
pd.DataFrame([
    ("S1", "FCA: UK EMIR Refit go-live 30 September 2024 (Market Watch 84)", "https://www.fca.org.uk/publications/newsletters/market-watch-84"),
    ("S2", "UK EMIR Refit: 204 fields, ISO 20022 XML, UTI/UPI (Simmons & Simmons; Sidley)", "https://www.simmons-simmons.com/en/publications/clp76gf8n02z0udeos8p4zej2/emir-refit-reporting-changes-recap-and-timeline"),
    ("S3", "UK EMIR Article 9: report no later than the working day following conclusion, modification or termination", "https://www.legislation.gov.uk/eur/2012/648/article/9"),
    ("S4", "ISO 17442 LEI check digits (ISO 7064 MOD 97-10), GLEIF", "https://www.gleif.org/en/about-lei/iso-17442-the-lei-code-structure"),
    ("S5", "AIFMD Level 2 Regulation 231/2013, Articles 7-8: gross and commitment methods", "https://www.legislation.gov.uk/eur/2013/231/contents"),
], columns=["id", "title", "url"]).to_csv(f"{D}/sources.csv", index=False)
print(f"our reports {len(R)}, counterparty reports {len(O)}, planted {len(key)}")
