# Evidence register — December 10, 2026

## Oracle 19c Data Guard switchover with one-way GoldenGate replication to two targets

In my self-directed lab, I switched the Oracle 19c primary role from `PRODB` to `PRDST`, recovered GoldenGate capture from its saved checkpoint, and verified a committed insert on both targets. The setup is **one-to-many and unidirectional**. The Oracle 19c → Oracle 26ai branch is homogeneous. The Oracle 19c → SQL Server 2022 branch is heterogeneous. Data Guard separately transports redo to the physical standby.

| Route | Validated path |
|---|---|
| Oracle 26ai | New Oracle 19c primary → Integrated Extract EXTNEW → xn → Integrated Replicat REPNEW → PDB23AI |
| SQL Server 2022 | New Oracle 19c primary → EXTNEW → xn → DISTMSNEW → Receiver Service → mn → REPMNEW → GG_TARGET |

## Prechecks and role change

1. In DGMGRL, `SHOW CONFIGURATION;` identified PRODB as primary and PRDST as physical standby. `VALIDATE DATABASE VERBOSE prdst;` reported readiness, no gap, zero measured transport and apply lag, and sufficient standby redo logs in both directions.
2. `SWITCHOVER TO prodb;` returned ORA-16558 because PRODB still held the primary role. Broker confirmed the role stayed on PRODB.
3. `SWITCHOVER TO prdst;` succeeded. The subsequent configuration showed PRDST primary, PRODB physical standby, Maximum Availability, and SUCCESS. SQL*Plus confirmed PRDST was PRIMARY and READ WRITE. Its database name still displayed as PRODB, so DB_UNIQUE_NAME distinguished the members.

## Capture recovery

1. The existing SRC19CROOT credential still pointed at the former primary. A fresh DBLOGIN returned ORA-01033. I changed the existing alias to the PRDST root service, verified DBLOGIN, and confirmed the original integrated outbound server SCNs were visible.
2. Admin Client acknowledged START, but EXTNEW returned to STOPPED. `VIEW REPORT EXTNEW` showed OGG-00303 and OGG-01668. The report identified ENABLE_GOLDENGATE_REPLICATION as disabled on PRDST.
3. An initial parameter change from the GoldenGate database session returned ORA-01031. I confirmed `CDB$ROOT`, the new primary role, and SPFILE usage, then made the change as SYSDBA on the new primary.

   ```sql
   SHOW CON_NAME
   SELECT db_unique_name, database_role, open_mode FROM v$database;
   SHOW PARAMETER enable_goldengate_replication
   SHOW PARAMETER spfile
   ALTER SYSTEM SET enable_goldengate_replication = TRUE SCOPE=BOTH;
   SHOW PARAMETER enable_goldengate_replication
   ```

4. I restarted EXTNEW from the saved checkpoint. Its redo read SCN advanced from 19787291 to 19826645, then 20047202. Checkpoint lag fell from roughly 14 hours to zero. I restarted the Oracle Replicat and confirmed the SQL Server distribution path was running.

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

The evidence covers the forward planned role change, manual GoldenGate reconnection, checkpoint recovery and one post-switchover insert. Switchback, unplanned failover, automatic service relocation, and all-workload reconciliation remain separate tests. Original screenshots are retained privately. This public record preserves the observed results without raw screenshots or connection details.

[Original implementation runbook](../../GoldenGate/runbooks/oracle19c-dataguard-to-oracle26ai-and-sqlserver2022.md) · [November 21 DML evidence](2026-11-21-one-to-many-cdc-evidence.md)
