"""Shared helpers for labs 07-09: holiday calendars, SQL INSERT writer, notebook writer."""
import datetime as dt, math, os
import pandas as pd
import nbformat as nbf

UK_HOLIDAYS = {dt.date(*d) for d in [
    (2024,1,1),(2024,3,29),(2024,4,1),(2024,5,6),(2024,5,27),(2024,8,26),(2024,12,25),(2024,12,26),
    (2025,1,1),(2025,4,18),(2025,4,21),(2025,5,5),(2025,5,26),(2025,8,25),(2025,12,25),(2025,12,26),
    (2026,1,1),(2026,4,3),(2026,4,6),(2026,5,4),(2026,5,25),(2026,8,31),(2026,12,25),(2026,12,28),
    (2027,1,1),(2027,3,26),(2027,3,29),(2027,5,3),(2027,5,31),(2027,8,30),(2027,12,27),(2027,12,28)]}
# TARGET2 closing days (EU euro settlement)
EU_HOLIDAYS = {dt.date(*d) for d in [
    (2026,1,1),(2026,4,3),(2026,4,6),(2026,5,1),(2026,12,25),(2026,12,26),
    (2027,1,1),(2027,3,26),(2027,3,29),(2027,5,1),(2027,12,25),(2027,12,26)]}

def is_bd(d, hol): return d.weekday() < 5 and d not in hol

def add_bd(d, n, hol):
    while n > 0:
        d += dt.timedelta(days=1)
        if is_bd(d, hol): n -= 1
    return d

def bd_between(a, b, hol):
    """Business days after a up to and including b (0 if b <= a)."""
    n, d = 0, a
    while d < b:
        d += dt.timedelta(days=1)
        if is_bd(d, hol): n += 1
    return n

def sql_val(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or (v is pd.NaT): return "NULL"
    if isinstance(v, (bool,)): return "1" if v else "0"
    if isinstance(v, (int,)) or (hasattr(v, 'dtype') and 'int' in str(getattr(v, 'dtype', ''))): return str(int(v))
    if isinstance(v, float): return repr(round(v, 6))
    s = str(v).replace("'", "''")
    return f"N'{s}'"

def inserts(table, df, chunk=100):
    cols = ", ".join(df.columns)
    out = []
    rows = [list(r) for r in df.itertuples(index=False)]
    for i in range(0, len(rows), chunk):
        vals = ",\n  ".join("(" + ", ".join(sql_val(x) for x in r) + ")" for r in rows[i:i+chunk])
        out.append(f"INSERT INTO dbo.{table} ({cols}) VALUES\n  {vals};")
    return "\n".join(out)

def write_nb(path, cells):
    nb = nbf.v4.new_notebook()
    nb.cells = [nbf.v4.new_markdown_cell(c[3:]) if c.startswith("MD:") else nbf.v4.new_code_cell(c) for c in cells]
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    nbf.write(nb, path)

def lei_check_digits(base18):
    """ISO 17442 / ISO 7064 MOD 97-10 check digits for an 18-character LEI base."""
    num = "".join(str(int(c, 36)) for c in base18 + "00")
    return f"{98 - int(num) % 97:02d}"

def lei_valid(lei):
    if not isinstance(lei, str) or len(lei) != 20 or not lei.isalnum() or lei != lei.upper(): return False
    return int("".join(str(int(c, 36)) for c in lei)) % 97 == 1

def isin_check_digit(base11):
    digits = "".join(str(int(c, 36)) for c in base11)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9: n -= 9
        total += n
    return str((10 - total % 10) % 10)

def isin_valid(isin):
    return isinstance(isin, str) and len(isin) == 12 and isin[:2].isalpha() and isin[-1].isdigit() \
        and isin_check_digit(isin[:11]) == isin[-1]
