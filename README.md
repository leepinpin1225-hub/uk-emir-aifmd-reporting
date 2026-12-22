# UK EMIR Refit trade reporting checks and AIFMD Annex IV leverage (practice project)

**Question:** can a regulatory reporting desk find every reporting error before the trade repository (TR) or the FCA does, and explain each one with a single root cause?
**Answer:** yes, on this practice book. Pre-submission checks caught **all 15 planted issues with no false alarms** across 213 reports. They also showed why order matters: **6 rejected new-trade reports dragged down 39 follow-up valuations**, so fixing 6 reports clears 45 rejections.

Run as of **22 December 2026** for a UK investment manager that reports OTC derivatives (rates, FX, equity and commodity swaps) for three funds. The **rules are real** (UK EMIR Refit, live 30 September 2024: ISO 20022 XML, 204 fields, LEI, UTI, UPI, daily valuations; AIFMD Level 2 leverage methods). **Funds, dealers, trades and LEIs are fictional**; the LEIs carry valid ISO 17442 check digits.

| | |
|---|---|
| Reports submitted / new trades | **213 / 31** |
| Planted issues caught | **15 of 15, 0 false alarms** |
| Cascade rejections explained | **39** follow-ups from **6** bad NEWTs (+2 sent before a late NEWT) |
| NEWT reported on time (by T+1) | **30 of 31** |
| Paired / matched with the dealer | **23 / 21 of 24** valid trades |
| AIFMD leverage, fund F1 / F2 | gross **419% / 385%**, commitment **219% / 255%** |

## What the desk checks

| Step | Check | Example caught |
|---|---|---|
| 1. Fields | LEI check digits (MOD 97-10); UTI starts with the generating LEI, 21–52 A–Z/0–9; UPI format; notional > 0; ISO currency; expiration ≥ effective | dealer LEI with wrong check digits; currency "GPB"; internal product code sent instead of a UPI |
| 2. Timeliness | NEWT by the end of the working day after execution (UK EMIR Art. 9) | trade executed 14 Dec, reported 17 Dec |
| 3. Lifecycle | duplicate NEWT; MODI for a UTI never reported; valuations after TERM; cascades linked to the root NEWT | a MODI for an unknown UTI; a valuation sent three days after termination |
| 4. Valuations | one VALU per live trade per working day | two days missing on one equity swap |
| 5. Pairing and matching | same UTI on both sides, opposite direction, same notional, currency, UPI, dates, price | both sides report BUY; notional off by £1m; dealer never reported |
| 6. AIFMD Annex IV | gross (no netting, cash out) and commitment (netting within a hedge set) | an FX forward nets away £116m of F2's gross exposure |

## What is in the folder

| | |
|---|---|
| `09_Reg_SQL_SSMS_Lab/lab_uk_emir_aifmd.sql` | SQL Server lab: LEI check-digit **function** (running MOD 97), rule table with CROSS APPLY (VALUES), lifecycle and cascade queries, pairing, leverage |
| `09_Reg_Python_Jupyter_Lab/lab_uk_emir_aifmd.ipynb` | Python lab with **YOUR TURN** cells and answers, plus interview questions |
| `09_Reg_Python_Project_Code/` | `generate_data.py`, `reporting_checks.py`, `make_sql.py`, `make_notebook.py` |
| `data/` | our reports, dealer reports, entities, currencies, UK holidays, AIFMD positions and NAV, answer key, sources |
| `outputs/` | `root_causes.csv`, `cascade_rejections.csv`, `aifmd_leverage.csv`, `summary.json` |

## Rebuild
```bash
pip install pandas numpy matplotlib nbformat
python 09_Reg_Python_Project_Code/generate_data.py
python 09_Reg_Python_Project_Code/reporting_checks.py
python 09_Reg_Python_Project_Code/make_sql.py
python 09_Reg_Python_Project_Code/make_notebook.py
```

## Sources
FCA *Market Watch 84* (UK EMIR Refit go-live, 30 September 2024); law-firm summaries of the 204 UK fields and ISO 20022 format; UK EMIR Article 9 (reporting deadline); GLEIF, ISO 17442 LEI structure; AIFMD Level 2 Regulation 231/2013, Articles 7–8. Links in `data/sources.csv`.

## Limits
Only the fields needed for these checks are modelled, not all 204. UPIs are synthetic DSB-style codes. Commitment netting is simplified to hedge sets given in the data; real netting and hedging must meet the Level 2 criteria.

*Practice project by Jane Lee. Not affiliated with any fund manager, bank or trade repository. Not legal or regulatory advice.*
