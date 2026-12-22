"""Writes 09_Reg_SQL_SSMS_Lab/lab_uk_emir_aifmd.sql from the CSVs in data/."""
import os, sys
import pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from common import inserts

D = f"{HERE}/data"
t = {n: pd.read_csv(f"{D}/{n}.csv") for n in ["sources", "entities", "currencies", "uk_bank_holidays", "our_reports",
                                                "counterparty_reports", "answer_key", "aifmd_positions", "aifmd_nav"]}

HEAD = r"""/* =====================================================================
   SSMS lab: UK EMIR Refit trade reporting and AIFMD Annex IV leverage
   ---------------------------------------------------------------------
   WHAT THIS PROJECT IS
   A practice regulatory reporting desk at a UK investment manager that reports
   OTC derivatives for three funds under UK EMIR (Refit live 30 September 2024),
   run as of 22 December 2026.
     1. Field validation  - LEI check digits, UTI and UPI format, notional, currency, dates
     2. Timeliness        - NEWT by the end of the working day after execution
     3. Lifecycle         - duplicate NEWT, MODI with no NEWT, reports after TERM, cascades
     4. Valuations        - one VALU per live trade per working day
     5. Pairing/matching  - our report vs the dealer's report of the same UTI
     6. AIFMD leverage    - gross and commitment methods for two funds
   DATA
   Rules are real; trades, funds, dealers and LEIs are FICTIONAL (LEIs carry valid
   check digits). 15 issues are planted: check yourself against dbo.answer_key.
   HOW TO RUN
   Open in SQL Server Management Studio and press F5, or one block at a time.
   ===================================================================== */
IF DB_ID('RegReportingLab') IS NULL CREATE DATABASE RegReportingLab;
GO
USE RegReportingLab;
GO
DROP TABLE IF EXISTS dbo.aifmd_nav;
DROP TABLE IF EXISTS dbo.aifmd_positions;
DROP TABLE IF EXISTS dbo.answer_key;
DROP TABLE IF EXISTS dbo.cpty_reports;
DROP TABLE IF EXISTS dbo.our_reports;
DROP TABLE IF EXISTS dbo.calendar;
DROP TABLE IF EXISTS dbo.uk_holidays;
DROP TABLE IF EXISTS dbo.currencies;
DROP TABLE IF EXISTS dbo.entities;
DROP TABLE IF EXISTS dbo.sources;

CREATE TABLE dbo.sources      (id VARCHAR(4) PRIMARY KEY, title NVARCHAR(300), url NVARCHAR(300));
CREATE TABLE dbo.entities     (entity_id VARCHAR(4) PRIMARY KEY, name NVARCHAR(60), role VARCHAR(10), lei CHAR(20));
CREATE TABLE dbo.currencies   (currency CHAR(3) PRIMARY KEY);
CREATE TABLE dbo.uk_holidays  (holiday DATE PRIMARY KEY);
CREATE TABLE dbo.our_reports  (report_id VARCHAR(8) PRIMARY KEY, uti VARCHAR(60), action_type CHAR(4), event_date DATE, reporting_ts DATETIME2(0),
                               reporting_cpty_lei VARCHAR(20), other_cpty_lei VARCHAR(20), cpty_side CHAR(4), asset_class CHAR(2),
                               contract_type CHAR(4), upi VARCHAR(20), notional DECIMAL(18,2), currency CHAR(3), execution_ts DATETIME2(0),
                               effective_date DATE, expiration_date DATE, price DECIMAL(12,4), valuation_amount DECIMAL(18,2));
CREATE TABLE dbo.cpty_reports (uti VARCHAR(60) PRIMARY KEY, reporting_cpty_lei VARCHAR(20), other_cpty_lei VARCHAR(20), cpty_side CHAR(4),
                               upi VARCHAR(20), notional DECIMAL(18,2), currency CHAR(3), execution_date DATE, effective_date DATE,
                               expiration_date DATE, price DECIMAL(12,4));
CREATE TABLE dbo.answer_key   (ref VARCHAR(80), [check] VARCHAR(30), root_cause NVARCHAR(200), owner NVARCHAR(60));
CREATE TABLE dbo.aifmd_positions (fund VARCHAR(4), position_id VARCHAR(4) PRIMARY KEY, instrument NVARCHAR(80), underlying NVARCHAR(60),
                                  exposure_gbp_m DECIMAL(10,1), hedge_group VARCHAR(20), is_cash BIT);
CREATE TABLE dbo.aifmd_nav    (fund VARCHAR(4) PRIMARY KEY, nav_gbp_m DECIMAL(10,1));
GO
"""

BODY = r"""
CREATE TABLE dbo.calendar (d DATE PRIMARY KEY, is_bd BIT);
WITH days AS (SELECT CAST('2026-12-01' AS DATE) AS d UNION ALL SELECT DATEADD(day, 1, d) FROM days WHERE d < '2027-01-31')
INSERT INTO dbo.calendar (d, is_bd)
SELECT d, CASE WHEN DATEDIFF(day, '19000101', d) % 7 IN (5, 6) OR d IN (SELECT holiday FROM dbo.uk_holidays) THEN 0 ELSE 1 END
FROM days OPTION (MAXRECURSION 100);
GO

/* ---------------------------------------------------------------------
   1a. LEI check digits (ISO 17442 = ISO 7064 MOD 97-10)
   Letters become numbers (A = 10 ... Z = 35). The 20-character LEI, read as one big
   number, must leave remainder 1 when divided by 97. The number is too long for
   BIGINT, so we keep a running remainder digit by digit.
   --------------------------------------------------------------------- */
CREATE OR ALTER FUNCTION dbo.lei_ok (@lei VARCHAR(20)) RETURNS BIT AS
BEGIN
    DECLARE @i INT = 1, @c CHAR(1), @digits VARCHAR(2), @j INT, @rem INT = 0;
    IF LEN(@lei) <> 20 RETURN 0;
    WHILE @i <= 20
    BEGIN
        SET @c = SUBSTRING(@lei, @i, 1);
        SET @digits = CASE WHEN @c LIKE '[0-9]' THEN @c ELSE CAST(ASCII(UPPER(@c)) - 55 AS VARCHAR(2)) END;
        SET @j = 1;
        WHILE @j <= LEN(@digits)
        BEGIN
            SET @rem = (@rem * 10 + CAST(SUBSTRING(@digits, @j, 1) AS INT)) % 97;
            SET @j += 1;
        END
        SET @i += 1;
    END
    RETURN CASE WHEN @rem = 1 THEN 1 ELSE 0 END;
END
GO

-- 1b. Every field rule in one pass: one row per report per failed rule
SELECT r.report_id, r.uti, r.action_type, v.[check]
INTO #field_errors
FROM dbo.our_reports r
CROSS APPLY (VALUES
    ('LEI_INVALID', CASE WHEN dbo.lei_ok(r.reporting_cpty_lei) = 0 OR dbo.lei_ok(r.other_cpty_lei) = 0 THEN 1 ELSE 0 END),
    ('UTI_FORMAT',  CASE WHEN LEN(r.uti) NOT BETWEEN 21 AND 52 OR LEFT(r.uti, 20) <> r.reporting_cpty_lei
                          OR r.uti COLLATE Latin1_General_BIN LIKE '%[^A-Z0-9]%' THEN 1 ELSE 0 END),
    ('UPI_FORMAT',  CASE WHEN LEN(r.upi) <> 12 OR LEFT(r.upi, 2) <> 'QZ' OR r.upi COLLATE Latin1_General_BIN LIKE '%[^A-Z0-9]%' THEN 1 ELSE 0 END),
    ('NOTIONAL',    CASE WHEN r.notional <= 0 THEN 1 ELSE 0 END),
    ('CURRENCY',    CASE WHEN r.currency NOT IN (SELECT currency FROM dbo.currencies) THEN 1 ELSE 0 END),
    ('DATE_ORDER',  CASE WHEN r.expiration_date < r.effective_date THEN 1 ELSE 0 END)
) v([check], failed)
WHERE v.failed = 1;
SELECT * FROM #field_errors ORDER BY report_id;

/* ---------------------------------------------------------------------
   2. TIMELINESS: a NEWT is due by the end of the working day after execution
   --------------------------------------------------------------------- */
SELECT r.report_id, r.uti, CAST(r.execution_ts AS DATE) AS executed, x.deadline, CAST(r.reporting_ts AS DATE) AS reported, 'LATE' AS [check]
FROM dbo.our_reports r
CROSS APPLY (SELECT MIN(c.d) AS deadline FROM dbo.calendar c WHERE c.d > CAST(r.execution_ts AS DATE) AND c.is_bd = 1) x
WHERE r.action_type = 'NEWT' AND CAST(r.reporting_ts AS DATE) > x.deadline;

/* ---------------------------------------------------------------------
   3. LIFECYCLE
   --------------------------------------------------------------------- */
-- 3a. Duplicate NEWT: keep the first submission per UTI
WITH n AS (SELECT report_id, uti, ROW_NUMBER() OVER (PARTITION BY uti ORDER BY reporting_ts) AS rn FROM dbo.our_reports WHERE action_type = 'NEWT')
SELECT report_id, uti, 'DUPLICATE_NEWT' AS [check] FROM n WHERE rn > 1;

-- 3b. MODI/VALU/TERM for a UTI with no NEWT at all, and no NEWT for the same trade under another UTI
SELECT r.report_id, r.uti, r.action_type, 'NO_NEWT' AS [check]
FROM dbo.our_reports r
WHERE r.action_type <> 'NEWT'
  AND NOT EXISTS (SELECT 1 FROM dbo.our_reports n WHERE n.action_type = 'NEWT' AND n.uti = r.uti)
  AND NOT EXISTS (SELECT 1 FROM dbo.our_reports n WHERE n.action_type = 'NEWT' AND n.reporting_cpty_lei = r.reporting_cpty_lei
                                                   AND n.execution_ts = r.execution_ts AND n.upi = r.upi);

-- 3c. Reports after a TERM
SELECT v.report_id, v.uti, v.event_date, t.event_date AS terminated_on, 'AFTER_TERM' AS [check]
FROM dbo.our_reports v JOIN dbo.our_reports t ON t.uti = v.uti AND t.action_type = 'TERM'
WHERE v.action_type = 'VALU' AND v.event_date > t.event_date;

-- 3d. Cascades: one bad NEWT gets every later report on that trade rejected.
--     Count them per root NEWT: this is why you fix the NEWT first.
SELECT n.report_id AS root_newt, COUNT(*) AS rejected_followers
FROM #field_errors f
JOIN dbo.our_reports n ON n.report_id = f.report_id AND n.action_type = 'NEWT'
JOIN dbo.our_reports r ON r.action_type <> 'NEWT' AND r.reporting_cpty_lei = n.reporting_cpty_lei
                      AND r.execution_ts = n.execution_ts   -- same fund, same execution time = same trade
GROUP BY n.report_id ORDER BY rejected_followers DESC;

/* ---------------------------------------------------------------------
   4. MISSING VALUATIONS: expected = every working day after execution up to 21 Dec (or TERM)
   --------------------------------------------------------------------- */
WITH live AS (
    SELECT n.uti, CAST(n.execution_ts AS DATE) AS executed,
           COALESCE((SELECT MIN(t.event_date) FROM dbo.our_reports t WHERE t.uti = n.uti AND t.action_type = 'TERM'), CAST('2026-12-21' AS DATE)) AS last_day
    FROM dbo.our_reports n
    WHERE n.action_type = 'NEWT' AND n.report_id NOT IN (SELECT report_id FROM #field_errors)
    GROUP BY n.uti, n.execution_ts)
SELECT l.uti, c.d AS missing_valuation_date, 'VALUATION_MISSING' AS [check]
FROM live l JOIN dbo.calendar c ON c.is_bd = 1 AND c.d > l.executed AND c.d <= l.last_day
WHERE NOT EXISTS (SELECT 1 FROM dbo.our_reports v WHERE v.uti = l.uti AND v.event_date = c.d AND v.action_type IN ('VALU', 'TERM'))
ORDER BY l.uti, c.d;

/* ---------------------------------------------------------------------
   5. PAIRING AND MATCHING with the dealer's report (valid, first NEWTs only)
   --------------------------------------------------------------------- */
WITH ours AS (
    SELECT * FROM (SELECT r.*, ROW_NUMBER() OVER (PARTITION BY uti ORDER BY reporting_ts) rn FROM dbo.our_reports r
                   WHERE action_type = 'NEWT' AND report_id NOT IN (SELECT report_id FROM #field_errors)) x WHERE rn = 1)
SELECT o.uti,
       CASE WHEN c.uti IS NULL THEN 'UNPAIRED'
            WHEN o.cpty_side = c.cpty_side THEN 'MISMATCH_SIDE'
            WHEN o.notional <> c.notional THEN 'MISMATCH_NOTIONAL'
            WHEN o.currency <> c.currency OR o.upi <> c.upi OR o.expiration_date <> c.expiration_date
              OR o.effective_date <> c.effective_date OR ABS(o.price - c.price) > 0.0001 THEN 'MISMATCH_OTHER'
            ELSE 'MATCHED' END AS status,
       o.cpty_side, c.cpty_side AS their_side, o.notional, c.notional AS their_notional
INTO #pairing
FROM ours o LEFT JOIN dbo.cpty_reports c ON c.uti = o.uti;
SELECT status, COUNT(*) AS trades FROM #pairing GROUP BY status;
SELECT * FROM #pairing WHERE status <> 'MATCHED';

/* ---------------------------------------------------------------------
   6. AIFMD ANNEX IV LEVERAGE (exposure / NAV)
   Gross: sum of absolute exposures, cash excluded, no netting.
   Commitment: net long and short positions within the same hedge set first.
   --------------------------------------------------------------------- */
WITH g AS (
    SELECT fund, SUM(ABS(exposure_gbp_m)) AS gross FROM dbo.aifmd_positions WHERE is_cash = 0 GROUP BY fund),
c AS (
    SELECT fund, SUM(ABS(net)) AS commitment
    FROM (SELECT fund, hedge_group, SUM(exposure_gbp_m) AS net FROM dbo.aifmd_positions WHERE is_cash = 0 GROUP BY fund, hedge_group) h
    GROUP BY fund)
SELECT n.fund, n.nav_gbp_m, g.gross, c.commitment,
       CAST(ROUND(100 * g.gross / n.nav_gbp_m, 0) AS INT) AS gross_leverage_pct,
       CAST(ROUND(100 * c.commitment / n.nav_gbp_m, 0) AS INT) AS commitment_leverage_pct
FROM dbo.aifmd_nav n JOIN g ON g.fund = n.fund JOIN c ON c.fund = n.fund;

-- YOUR TURN: which hedge set in fund F2 drives the gap between gross and commitment leverage? (answer below)

/* ---------------------------------------------------------------------
   7. ANSWER CHECK
   --------------------------------------------------------------------- */
SELECT [check], ref, root_cause, owner FROM dbo.answer_key ORDER BY owner, [check];

/* ANSWER to YOUR TURN (6):
SELECT hedge_group, SUM(ABS(exposure_gbp_m)) AS gross, ABS(SUM(exposure_gbp_m)) AS net
FROM dbo.aifmd_positions WHERE fund = 'F2' AND is_cash = 0 GROUP BY hedge_group ORDER BY gross - ABS(SUM(exposure_gbp_m)) DESC;
-- FX_USD: the forward cancels the USD exposure of the US book (118 gross, 2 net).
*/
DROP TABLE IF EXISTS #pairing;
DROP TABLE IF EXISTS #field_errors;
"""

sql = HEAD
for name, table in [("sources", "sources"), ("entities", "entities"), ("currencies", "currencies"), ("uk_bank_holidays", "uk_holidays"),
                    ("our_reports", "our_reports"), ("counterparty_reports", "cpty_reports"), ("aifmd_positions", "aifmd_positions"),
                    ("aifmd_nav", "aifmd_nav")]:
    sql += inserts(table, t[name]) + "\n"
sql += inserts("answer_key", t["answer_key"].rename(columns={"check": "[check]"})) + "\nGO\n" + BODY
os.makedirs(f"{HERE}/09_Reg_SQL_SSMS_Lab", exist_ok=True)
open(f"{HERE}/09_Reg_SQL_SSMS_Lab/lab_uk_emir_aifmd.sql", "w", encoding="utf-8").write(sql)
print("wrote", len(sql.splitlines()), "lines")
