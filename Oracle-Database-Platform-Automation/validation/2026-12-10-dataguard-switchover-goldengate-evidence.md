# Evidence register — December 10, 2026

## Oracle 19c Data Guard switchover and switchback with one-way GoldenGate replication to two targets

In my self-directed lab, I switched the Oracle 19c primary role from `PRODB` to `PRDST`, recovered GoldenGate capture from its saved checkpoint, and verified a committed insert on both targets. I then switched the primary role back to `PRODB` and checked an insert, update and delete on both targets. The setup is **one-to-many and unidirectional**. The Oracle 19c → Oracle 26ai branch is homogeneous. The Oracle 19c → SQL Server 2022 branch is heterogeneous. Data Guard separately transports redo to the physical standby.

## At a glance

| Area | Result |
|---|---|
| Outcome | I completed the planned round trip: switchover to PRDST and switchback to PRODB. Replication to both targets resumed from the saved checkpoint, and every test change was applied once on each target with zero discards. |
| Data Guard | Broker switchover and switchback in Maximum Availability, prechecked with `VALIDATE DATABASE VERBOSE` |
| GoldenGate | Integrated Extract recovered on the new primary. The Oracle Replicat and the SQL Server distribution path resumed. |
| Problems solved | Credential still pointing at the old primary (ORA-01033), GoldenGate replication disabled on the new primary (OGG-00303 / OGG-01668), missing privilege for the parameter change (ORA-01031) |
| Validated on | Oracle AI Database 26ai and SQL Server 2022 |

| Route | Validated path |
|---|---|
| Oracle 26ai | New Oracle 19c primary → Integrated Extract EXTNEW → xn → Integrated Replicat REPNEW → PDB23AI |
| SQL Server 2022 | New Oracle 19c primary → EXTNEW → xn → DISTMSNEW → Receiver Service → mn → REPMNEW → GG_TARGET |

This run used the groups EXTNEW, REPNEW, DISTMSNEW and REPMNEW. Earlier records in this repository use EXTTEST, REPCUT, DISTMSSQL and REPMSSQL. After a system crash, EXTTEST, REPCUT and REPMSSQL would not start. Recovery took longer than it was worth for a lab, so I created new groups instead of spending more time on the old ones. This record covers changes made after the new groups were created.

## Prechecks and role change

1. In DGMGRL, I ran `SHOW CONFIGURATION;`, which showed PRODB as primary and PRDST as physical standby. I then ran `VALIDATE DATABASE VERBOSE prdst;`. It reported the standby ready for switchover, with no gap, zero transport and apply lag, and enough standby redo logs in both directions.
2. I first ran `SWITCHOVER TO prodb;`. Broker returned ORA-16558 because PRODB was already the primary, and it left the configuration unchanged.
3. I then ran `SWITCHOVER TO prdst;`, and it succeeded. The configuration showed PRDST as primary, PRODB as physical standby, Maximum Availability, and SUCCESS. In SQL*Plus I confirmed PRDST was PRIMARY and READ WRITE. Its database name still showed as PRODB, so I used DB_UNIQUE_NAME to tell the two apart.

## Capture recovery

1. My existing SRC19CROOT credential still pointed at the former primary, so a fresh DBLOGIN returned ORA-01033. I changed the existing alias to the PRDST root service, verified DBLOGIN, and confirmed the original integrated outbound server SCNs were visible.
2. I started EXTNEW. Admin Client accepted the command, but the Extract went back to STOPPED. I checked `VIEW REPORT EXTNEW` and found OGG-00303 and OGG-01668, with ENABLE_GOLDENGATE_REPLICATION disabled on PRDST.
3. My first attempt to change the parameter from the GoldenGate database session returned ORA-01031. I confirmed `CDB$ROOT`, the new primary role, and SPFILE usage, then made the change as SYSDBA on the new primary.

   ```sql
   SHOW CON_NAME
   SELECT db_unique_name, database_role, open_mode FROM v$database;
   SHOW PARAMETER enable_goldengate_replication
   SHOW PARAMETER spfile
   ALTER SYSTEM SET enable_goldengate_replication = TRUE SCOPE=BOTH;
   SHOW PARAMETER enable_goldengate_replication
   ```

4. I restarted EXTNEW from the saved checkpoint. Its redo read SCN advanced from 19787291 to 19826645, then 20047202. Checkpoint lag fell from roughly 14 hours to zero. Lag shows the age of the last change Extract processed, so the 14 hours was the backlog from the time capture was not running, and it cleared as Extract caught up. I restarted the Oracle Replicat and confirmed the SQL Server distribution path was running.

## Post-switchover validation

I committed this test insert in PRODBHR on PRDST.

```sql
INSERT INTO hola.test1 (id, name)
VALUES (900202, 'GG_PRDST_SWITCHOVER');
COMMIT;
```

| Evidence | Observed state |
|---|---|
| Oracle 26ai SQL*Plus | PDB23AI.HOLA.TEST1 returned one row for ID 900202 with GG_PRDST_SWITCHOVER |
| SQL Server 2022 SSMS | GG_TARGET.dbo.TEST1 returned one row for ID 900202 with GG_PRDST_SWITCHOVER |
| GoldenGate Admin Client | EXTNEW resumed, checkpoint advanced, and checkpoint lag reached zero |

Target verification used `SELECT id, name FROM hola.test1 WHERE id = 900202;` in PDB23AI and `SELECT id, name FROM GG_TARGET.dbo.TEST1 WHERE id = 900202;` in SSMS.

## Switchback validation — PRDST to PRODB

For the switchback, I stopped EXTNEW, pointed the existing SRC19CROOT credential alias back at the PRODB root service with `ALTER CREDENTIALSTORE REPLACE USER`, and restarted Extract on PRODB as primary. It started normally with no errors. `ENABLE_GOLDENGATE_REPLICATION` was already enabled on PRODB, so only the connection needed to change.

After returning the primary role to PRODB, I ran three separately committed operations on `PRODBHR.HOLA.TEST1` using ID `900203`. I inserted `GG_PRODB_SWITCHBACK`, updated it to `GG_PRODB_UPDATED`, and then deleted the row.

| Evidence | Oracle 26ai — REPNEW | SQL Server 2022 — REPMNEW |
|---|---|---|
| Target queries for ID 900203 | Inserted value, updated value, then zero rows | Final query returned zero rows |
| Cumulative TEST1 statistics | 2 inserts, 1 update, 1 delete, 0 discards | 2 inserts, 1 update, 1 delete, 0 discards |
| Runtime status | RUNNING, inbound server ATTACHED, zero checkpoint lag | RUNNING, zero checkpoint lag |
| Trail read checkpoint | xn000000003, RBA 3038 | mn000000003, RBA 3082 |
| Source CSN reported | High watermark 20165942 | Last committed transaction 20165942 |

REPNEW also reported one insert, one update and one delete, with zero discards, in its hourly window starting at 10:00 AM Central. The cumulative counts on both branches match what I ran: the earlier switchover insert (ID 900202) plus the three switchback changes. On Oracle 26ai I checked each value as it changed. On SQL Server I checked the final state directly, and the Replicat counts show the insert and update were applied too. The two RBA values are positions in separate trails, so they aren't meant to match.

## What I learned

- **GoldenGate settings live in each database's own spfile.** Data Guard ships redo, not initialization parameters, so `ENABLE_GOLDENGATE_REPLICATION` was still off on PRDST when it became primary. Both members now have it set, and the switchback confirmed it: Extract started cleanly on PRODB with only a connection change. It belongs on every switchover precheck list.
- **A role-based service would remove the manual reconnect.** The credential alias pointed at the old primary's service, so Extract needed an alias change by hand. A service that runs only on whichever database is primary lets Extract reconnect after a role change without edits.
- **Confirm roles right before acting.** Broker refused a switchover aimed at the database that was already primary (ORA-16558) and left the configuration unchanged. Running `SHOW CONFIGURATION` immediately before the command avoids that.

## Scope and next tests

This record covers the planned round trip, the manual GoldenGate reconnection, checkpoint recovery, and the TEST1 checks above. Unplanned failover, automatic service relocation and full-workload reconciliation are my next tests. I've kept the original screenshots private and left connection details out of this public record.

[Original implementation runbook](../../GoldenGate/runbooks/oracle19c-dataguard-to-oracle26ai-and-sqlserver2022.md) · [November 21 DML evidence](2026-11-21-one-to-many-cdc-evidence.md)
