"""Writes 09_Reg_Python_Jupyter_Lab/lab_uk_emir_aifmd.ipynb."""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from common import write_nb

cells = [
"""MD:# Python lab: UK EMIR Refit trade reporting and AIFMD Annex IV leverage

**What this project is.** A practice regulatory reporting desk at a UK investment manager that reports OTC derivatives for three funds under **UK EMIR** (Refit live since 30 September 2024: ISO 20022 XML, 204 fields, LEI, UTI, UPI, daily valuations), run as of **22 December 2026**. The last section computes **AIFMD Annex IV** leverage for two of the funds.

The rules are real; funds, dealers, trades and LEIs are **fictional** (the LEIs carry valid check digits). **15 issues are planted**, with an answer key.

**What you practise here**
1. **Field validation**: LEI check digits, UTI and UPI format, notional, currency, dates.
2. **Timeliness**: a new trade (NEWT) is due by the end of the working day after execution.
3. **Lifecycle**: duplicate NEWT, a MODI with no NEWT, valuations after TERM, and **cascades**.
4. **Missing valuations**, then **pairing and matching** with the dealer's report.
5. **AIFMD leverage**: gross and commitment methods. Interview questions at the end.""",
"""import pandas as pd, numpy as np, os, re, datetime as dt
import matplotlib.pyplot as plt
ROOT = next(r for r in ('.', '..', '../..') if os.path.exists(f'{r}/data/our_reports.csv'))
D = f'{ROOT}/data'
rep = pd.read_csv(f'{D}/our_reports.csv', parse_dates=['reporting_ts', 'execution_ts'])
for c in ['event_date', 'effective_date', 'expiration_date']: rep[c] = pd.to_datetime(rep[c]).dt.date
cp  = pd.read_csv(f'{D}/counterparty_reports.csv')
ccy = set(pd.read_csv(f'{D}/currencies.csv').currency)
hol = set(pd.to_datetime(pd.read_csv(f'{D}/uk_bank_holidays.csv').holiday).dt.date)
key = pd.read_csv(f'{D}/answer_key.csv')
def next_bd(d):
    d += dt.timedelta(days=1)
    while d.weekday() >= 5 or d in hol: d += dt.timedelta(days=1)
    return d
rep.action_type.value_counts()""",
"""MD:## 1. Field validation
### 1a. YOUR TURN: LEI check digits
An LEI has 20 characters; the last two are check digits (ISO 17442, MOD 97-10). Turn letters into numbers (A = 10 … Z = 35), read the whole thing as one number: it must leave **remainder 1** when divided by 97. Write `lei_ok(lei)`.""",
"""# YOUR TURN
""",
"""# Answer
def lei_ok(lei):
    if not isinstance(lei, str) or len(lei) != 20 or not lei.isalnum(): return False
    return int(''.join(str(int(c, 36)) for c in lei)) % 97 == 1
print(lei_ok('HWUPKR0MPOU8FGXBT394'))   # Apple Inc.'s real LEI: True
rep[~rep.reporting_cpty_lei.map(lei_ok) | ~rep.other_cpty_lei.map(lei_ok)][['report_id', 'action_type', 'other_cpty_lei']]""",
"""MD:### 1b. The other field rules
UTI: 21–52 upper-case letters and digits, **starting with the LEI of the entity that generated it**. UPI: 12 characters, DSB-style starting with QZ. Notional above zero, a real currency code, expiration on or after effective date.""",
"""rules = {
    'UTI_FORMAT': lambda r: not (re.fullmatch(r'[A-Z0-9]{21,52}', str(r.uti)) and str(r.uti)[:20] == r.reporting_cpty_lei),
    'UPI_FORMAT': lambda r: not re.fullmatch(r'QZ[A-Z0-9]{10}', str(r.upi)),
    'NOTIONAL':   lambda r: r.notional <= 0,
    'CURRENCY':   lambda r: r.currency not in ccy,
    'DATE_ORDER': lambda r: r.expiration_date < r.effective_date,
    'LEI_INVALID': lambda r: not (lei_ok(r.reporting_cpty_lei) and lei_ok(r.other_cpty_lei)),
}
field = pd.DataFrame([(r.report_id, r.uti, r.action_type, k) for r in rep.itertuples() for k, f in rules.items() if f(r)],
                     columns=['report_id', 'uti', 'action_type', 'check'])
field""",
"""MD:## 2. Timeliness
UK EMIR Article 9: report **no later than the working day following** execution, modification or termination.""",
"""newt = rep[rep.action_type == 'NEWT'].copy()
newt['deadline'] = newt.execution_ts.dt.date.map(next_bd)
late = newt[newt.reporting_ts.dt.date > newt.deadline]
print(f'NEWT on time: {len(newt) - len(late)} of {len(newt)}')
late[['report_id', 'execution_ts', 'deadline', 'reporting_ts']]""",
"""MD:## 3. Lifecycle and cascades
### 3a. YOUR TURN: duplicates, orphans and reports after TERM
Find (i) a second NEWT for the same UTI, (ii) a MODI/VALU/TERM for a UTI with no NEWT (and no NEWT for the same trade under another UTI: same fund, same execution time), (iii) a VALU dated after the trade's TERM.""",
"""# YOUR TURN
""",
"""# Answer
dups = newt.sort_values('reporting_ts')[newt.sort_values('reporting_ts').duplicated('uti')]
same_trade = set(zip(newt.reporting_cpty_lei, newt.execution_ts))
orphan = rep[(rep.action_type != 'NEWT') & (~rep.uti.isin(newt.uti)) &
             np.array([(l, e) not in same_trade for l, e in zip(rep.reporting_cpty_lei, rep.execution_ts)])]
term = rep[rep.action_type == 'TERM'].set_index('uti').event_date
after = rep[(rep.action_type == 'VALU') & rep.uti.isin(term.index)]
after = after[after.event_date > after.uti.map(term)]
pd.concat([dups.assign(check='DUPLICATE_NEWT'), orphan.assign(check='NO_NEWT'), after.assign(check='AFTER_TERM')])[['report_id', 'uti', 'action_type', 'check']]""",
"""MD:### 3b. Cascades: why you fix the NEWT first
If a NEWT is rejected, every later valuation on that trade is rejected too ("trade not found"). Count the followers of each bad NEWT.""",
"""bad = newt[newt.report_id.isin(field.report_id)][['report_id', 'reporting_cpty_lei', 'execution_ts']]
foll = rep[rep.action_type != 'NEWT'].merge(bad, on=['reporting_cpty_lei', 'execution_ts'], suffixes=('', '_root'))
casc = foll.groupby('report_id_root').size().sort_values(ascending=False)
print(f'{len(bad)} bad NEWTs cause {casc.sum()} rejected follow-up reports')
ax = casc.plot.bar(figsize=(6, 2.6), color='#056DAE'); ax.set_title('Rejected follow-ups per bad NEWT'); plt.show()""",
"""MD:## 4. Missing valuations, then pairing and matching
Every live trade needs a valuation for every working day after execution (until TERM). Then pair each valid NEWT with the dealer's report by UTI and compare the economics.""",
"""valid = newt[~newt.report_id.isin(field.report_id)].drop_duplicates('uti')
have = set(zip(rep.uti, rep.event_date))
missing = []
for r in valid.itertuples():
    d, end = next_bd(r.execution_ts.date()), min(term.get(r.uti, dt.date(2026, 12, 21)), dt.date(2026, 12, 21))
    while d <= end:
        if (r.uti, d) not in have: missing.append((r.uti, d))
        d = next_bd(d)
display(pd.DataFrame(missing, columns=['uti', 'missing_valuation']))
m = valid.merge(cp, on='uti', how='left', suffixes=('', '_cp'))
m['status'] = np.select([m.cpty_side_cp.isna(), m.cpty_side == m.cpty_side_cp, m.notional != m.notional_cp],
                        ['UNPAIRED', 'MISMATCH_SIDE', 'MISMATCH_NOTIONAL'], default='MATCHED')
m.status.value_counts()""",
"""MD:### 4b. YOUR TURN: one root cause per problem
Put together every finding from sections 1–4 (not the cascades) and compare with `key`. Did you catch all 15, with no false alarms? Who owns most of them?""",
"""# YOUR TURN
""",
"""# Answer
finds = set(zip(field.report_id, field.check)) | set(zip(late.report_id, ['LATE'] * len(late))) \\
      | set(zip(dups.report_id, ['DUPLICATE_NEWT'] * len(dups))) | set(zip(orphan.report_id, ['NO_NEWT'] * len(orphan))) \\
      | {(u, 'AFTER_TERM') for u in after.uti} | {(f'{u}|{d}', 'VALUATION_MISSING') for u, d in missing} \\
      | {(u, s) for u, s in zip(m.uti, m.status) if s != 'MATCHED'}
planted = set(zip(key.ref, key.check))
print(f'caught {len(finds & planted)} of {len(planted)}, false alarms {len(finds - planted)}')
key.owner.value_counts()""",
"""MD:## 5. AIFMD Annex IV leverage
**Gross method:** sum of absolute exposures (derivatives converted into the equivalent underlying position), cash excluded, no netting. **Commitment method:** long and short positions in the same underlying, or in a recognised hedge, are netted first. Leverage = exposure ÷ NAV.""",
"""pos = pd.read_csv(f'{D}/aifmd_positions.csv'); nav = pd.read_csv(f'{D}/aifmd_nav.csv').set_index('fund').nav_gbp_m
nc = pos[pos.is_cash == 0]
lev = pd.DataFrame({'gross': nc.groupby('fund').exposure_gbp_m.apply(lambda s: s.abs().sum()),
                    'commitment': nc.groupby(['fund', 'hedge_group']).exposure_gbp_m.sum().abs().groupby('fund').sum()})
lev['nav'] = nav
lev['gross_%'] = (lev.gross / lev.nav * 100).round(); lev['commitment_%'] = (lev.commitment / lev.nav * 100).round()
lev""",
"""MD:### 5b. YOUR TURN: what drives the gap in fund F2?
For each hedge set in F2, compare gross and net exposure. Which one closes most of the gap, and why can't the long and short UK books be netted?""",
"""# YOUR TURN
""",
"""# Answer
f2 = nc[nc.fund == 'F2'].groupby('hedge_group').exposure_gbp_m.agg(gross=lambda s: s.abs().sum(), net=lambda s: abs(s.sum()))
f2['netted_away'] = f2.gross - f2.net
f2.sort_values('netted_away', ascending=False)
# FX_USD: the forward cancels the USD exposure of the US book. The UK long and short books hold DIFFERENT stocks,
# so they are not the same underlying and cannot be netted under the commitment method.""",
"""MD:## 6. Interview questions
1. **A TR rejects 40 valuations overnight. Where do you start?** Group the rejections by trade and look for the NEWT. Here 6 bad NEWTs explain 39 rejected follow-ups: fix and resubmit 6 reports, not 40.
2. **The dealer's report doesn't pair with ours. What do you check?** That both sides use the same UTI (who generates it is agreed in advance), then the LEIs, then whether the dealer has reported at all.
3. **When do you notify the FCA?** When a reporting issue is significant (many reports, a long time, or a systemic cause), the firm notifies the regulator promptly. Keep the root cause, scope, fix and date ready.
4. **Gross 385% but commitment 255%: which goes in Annex IV?** Both. AIFMD asks for leverage under both methods; the difference shows how much is hedging and netting.

*Limits: UPIs are synthetic DSB-style codes; only a subset of the 204 UK EMIR fields is modelled; commitment netting is simplified to hedge sets defined in the data.*""",
]
write_nb(f"{HERE}/09_Reg_Python_Jupyter_Lab/lab_uk_emir_aifmd.ipynb", cells)
print("notebook written")
