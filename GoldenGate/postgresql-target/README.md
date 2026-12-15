# PostgreSQL 16 as a third GoldenGate target — built as code

**Status: PostgreSQL target built by the playbook on my `pgtarget` VM (2026-12-12); GoldenGate for PostgreSQL software installed and the `PG_DEP` deployment created silently by Ansible (2026-12-13); GoldenGate route not yet built.** CI proves the SQL, playbook syntax and validation logic. The live run below proves the PostgreSQL build. I'll mark the route implemented only after the GoldenGate rows of the evidence log are filled in from a real run.

PostgreSQL becomes a third branch off the same `xn` trail as my Oracle 26ai and SQL Server 2022 targets. EXTNEW and the existing routes don't change.

| Route | Path |
|---|---|
| Oracle 26ai | Oracle 19c primary → EXTNEW → `xn` → REPNEW → PDB23AI |
| SQL Server 2022 | EXTNEW → `xn` → DISTMSNEW → Receiver → `mn` → REPMNEW → GG_TARGET |
| PostgreSQL 16 (new) | EXTNEW → `xn` → DISTPGNEW → Receiver → `pn` → REPPGNEW → `ggtarget` |

## What's in this folder

| Path | What it does |
|---|---|
| `ansible/site.yml` | Builds the `pgtarget` VM: PostgreSQL 16 from Oracle Linux AppStream (or the PGDG repo), `pg_hba.conf`, the role, database, schemas and table, and optionally the GoldenGate ODBC DSN. Safe to re-run. |
| `ansible/goldengate_install.yml` | Silent install of the GoldenGate for PostgreSQL software: checks the zip's SHA-256 against my software manifest, unzips it, fills in the response file template shipped in the zip (`INSTALL_OPTION=PostgreSQL`), runs `runInstaller -silent` as `oracle` and `orainstRoot.sh` as root. Safe to re-run. |
| `ansible/goldengate_deploy.yml` + `ansible/oggca_pg_dep.rsp.j2` | Creates a new Service Manager and the `PG_DEP` deployment with `oggca.sh -silent` (non-secure, ports 7850 to 7854 on localhost). The admin password comes from Ansible Vault; the response file holding it is readable only by `oracle` and deleted after the run. Safe to re-run. |
| `ansible/teardown.yml` | Removes everything the playbooks built (GoldenGate home, deployment, inventory, PostgreSQL packages and data), keeping the installer zip. Refuses to run unless the host is named: `-e confirm_teardown=<hostname>`. See [REBUILD.md](REBUILD.md) for the full teardown and rebuild steps. |
| `ansible/group_vars/pgtarget/main.yml` | Non-secret settings. The password lives in an Ansible Vault file kept out of Git. |
| `sql/` | Versioned, idempotent SQL: `000` role and database, `001` schemas, `002` target table. |
| `goldengate/` | `REPPGNEW.prm` and `pg_dep_setup.oby` for the PostgreSQL deployment. |
| `scripts/validate_targets.py` | Checks one test row on all three targets and prints a Markdown evidence table. |
| `tests/` | Unit tests for the validation script, using fake connections. |

CI (`.github/workflows/postgresql-target.yml`) runs on every PR that touches this folder. It applies the SQL twice against a PostgreSQL 16 container to prove it's idempotent, checks that `ggadmin` can insert, update, delete and create its checkpoint table, checks the primary key, syntax-checks the playbook and runs the unit tests.

## How a change flows

1. **Change on a branch.** Edit the SQL, playbook or GoldenGate files and open a PR.
2. **CI gates it.** The PR can't merge until the PostgreSQL target checks pass.
3. **Apply from `main`.** Run the playbook against `pgtarget`. A second run should report no changes.
4. **Wire up GoldenGate** with the files in `goldengate/`, in the order below.
5. **Validate** with `validate_targets.py` and commit the evidence.

## Run it

### 1. Build the PostgreSQL target

On the control node (the hub, or any machine with Ansible that can SSH to `pgtarget`):

```bash
cd GoldenGate/postgresql-target/ansible
cp inventory.example.ini inventory.ini          # set ansible_host and ansible_user
ansible-vault create group_vars/pgtarget/vault.yml   # pg_ggadmin_password: "..."
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i inventory.ini site.yml --ask-become-pass --ask-vault-pass
ansible-playbook -i inventory.ini site.yml --ask-become-pass --ask-vault-pass   # expect changed=0
```

Before the first run, make the column types in `sql/002_hola_test1.sql` match `DESC hola.test1` on the Oracle source.

`pg_source` in `group_vars/pgtarget/main.yml` picks where PostgreSQL comes from. It defaults to `appstream`, the Oracle Linux `postgresql:16` module, which is what my `pgtarget` VM already has (data directory `/var/lib/pgsql/data`, service `postgresql`). Set it to `pgdg` for the PostgreSQL project's own packages. Don't switch sources on a host that already has PostgreSQL installed, because the two use different paths and would run side by side.

### 2. Install GoldenGate for PostgreSQL

Copy `V1054822-01.zip` (GoldenGate 26ai for PostgreSQL) from the software depot to `/u01/software` on `pgtarget`, then install the software silently:

```bash
ansible-playbook -i inventory.ini goldengate_install.yml --ask-become-pass --ask-vault-pass
ansible-playbook -i inventory.ini goldengate_install.yml --ask-become-pass --ask-vault-pass   # expect changed=0
```

The playbook stops before installing if the zip's SHA-256 doesn't match `ogg_pg_zip_sha256`. The response file it writes to `/u01/software/ogg_pg_install.rsp` holds no passwords: a software-only install needs four values, the same as my GoldenGate for SQL Server install file.

Then create the Service Manager and `PG_DEP` deployment silently. Add the GoldenGate admin password to the vault first (at least 12 characters with upper case, lower case, a digit and a special character):

```bash
ansible-vault edit group_vars/pgtarget/vault.yml      # add: ogg_pg_admin_password: "..."
ansible-playbook -i inventory.ini goldengate_deploy.yml --ask-become-pass --ask-vault-pass
ansible-playbook -i inventory.ini goldengate_deploy.yml --ask-become-pass --ask-vault-pass   # expect changed=0
```

| Setting | Value |
|---|---|
| Service Manager / Admin / Distribution / Receiver / Metrics | 7850 / 7851 / 7852 / 7853 / 7854 on `localhost` |
| Folders | `/u01/app/ogg_pg_deploy/ServiceManager`, `/u01/app/ogg_pg_deploy/PG_DEP` |
| Security | Non-secure, like my other lab deployments |
| Start at boot | Not set by `oggca` (see the incident row in the evidence log); added as a separate step |
| GoldenGate schema | `ggadmin` |

Then re-run `site.yml`: once the driver `datadirect/lib/ggpsql25.so` exists in the GoldenGate home, it writes `/u01/app/ogg_pg/odbc.ini` with the `GGTARGET` DSN. On a host without GoldenGate yet, that step is skipped. Point `ODBCINI` for `PG_DEP` at that file in Service Manager and restart the deployment.

In the Admin Client connected to `PG_DEP`:

```
ALTER CREDENTIALSTORE ADD USER ggadmin@GGTARGET ALIAS PGTARGET DOMAIN OracleGoldenGate
```

### 3. Distribution path first, then the instantiation SCN

The order matters, so nothing is missed or applied twice:

1. On the hub (DEP1), create DISTPGNEW from `xn` to the `PG_DEP` Receiver with target trail `pn`, copying DISTMSNEW's settings. Set it to **begin at the start of the current `xn` sequence**, not "now". Confirm `pn` files appear on `pgtarget`.
2. On the Oracle 19c primary, record `SELECT current_scn FROM v$database;`.
3. Export `PRODBHR.HOLA.TEST1` `AS OF SCN <that SCN>` and load it with `\copy`. The PostgreSQL row count must equal the Oracle count at that SCN.

### 4. Replicat

Copy `goldengate/REPPGNEW.prm` into `PG_DEP`, then run `goldengate/pg_dep_setup.oby` in the Admin Client (`OBEY <path>/pg_dep_setup.oby`). Start Replicat just after the instantiation SCN:

```
START REPLICAT REPPGNEW, AFTERCSN <instantiation SCN>
```

### 5. Validate and record evidence

Commit an insert, an update and a delete for ID 900301 on the Oracle 19c primary, one at a time. After each one, run:

```bash
export PG_CONNINFO="host=pgtarget dbname=ggtarget user=ggadmin"   # plus PGPASSWORD
export ORA26_DSN=... ORA26_USER=... ORA26_PASSWORD=...
export MSSQL_ODBC="DRIVER={ODBC Driver 18 for SQL Server};SERVER=...;DATABASE=GG_TARGET;UID=...;PWD=...;TrustServerCertificate=yes"
python scripts/validate_targets.py --id 900301 --expect GG_PG_INSERT --require-all
python scripts/validate_targets.py --id 900301 --expect GG_PG_UPDATED --require-all
python scripts/validate_targets.py --id 900301 --absent --require-all
```

Each run prints a Markdown table to paste into the evidence record. Also record `STATS REPLICAT REPPGNEW` (expect 1 insert, 1 update, 1 delete, 0 discards) and confirm REPNEW and REPMNEW are still running with zero lag.

## Rollback

The new route doesn't touch EXTNEW or the existing targets. To remove it: stop and delete REPPGNEW, stop and delete DISTPGNEW on the hub, and remove the `pn` trail files. On `pgtarget`, `DROP DATABASE ggtarget;` and `DROP ROLE ggadmin;` remove everything the SQL created.

## Known limits

- GoldenGate for PostgreSQL replicates DML (insert, update, delete), not DDL. Schema changes are applied to PostgreSQL by hand, before the first row that uses them.
- Replicating `TRUNCATE` needs `GETTRUNCATES` on both Extract and Replicat.
- Check every column against the supported data types for your GoldenGate release before adding more tables.
- The table DDL was mapped by hand, not with a schema conversion tool.
- `ggadmin` owns the `hola` schema to keep the lab simple. Tightening this to least privilege is a follow-up.

## Rebuild from scratch (2026-12-13)

To prove the build is reproducible, I made a full clone of the `pgtarget` VM (new IP 192.168.4.116, original powered off) and removed everything the playbooks create: the PostgreSQL packages and data folder, the GoldenGate home, the deployment folders, the Oracle inventory and `/etc/oraInst.loc`. I kept only the installer zip in `/u01/software` (the `acl` package also stayed installed). Then I rebuilt it, recording the whole session with `script` and `ANSIBLE_LOG_PATH`.

| # | Step | Recap | Time |
|---|---|---|---|
| 1 | `site.yml`: PostgreSQL 16, `pg_hba`, `ggadmin`, `ggtarget`, schemas, `hola.test1` | `ok=19 changed=9 failed=0 skipped=4` | 0m50s |
| 2 | `goldengate_install.yml`: checksum, unzip, silent `runInstaller`, `orainstRoot.sh` | `ok=16 changed=6 failed=0` | 3m42s |
| 3 | `goldengate_deploy.yml`: Service Manager and `PG_DEP` via silent `oggca` | `ok=12 changed=4 failed=0 skipped=2` | 1m38s |
| 4 | `site.yml` again: writes `odbc.ini` now that the driver exists | `ok=19 changed=1 failed=0 skipped=3` | 1m05s |
| 5 | Manual: `ODBCINI` added in the Service Manager console; `PG_DEP` stopped and started through the REST API (`PATCH /services/v2/deployments/PG_DEP`, status `stopped` then `running`) | New `adminsrvr` started 15:47:34 with `ODBCINI=/u01/app/ogg_pg/odbc.ini` | |
| 6 | Manual, Admin Client: credential, login, checkpoint table | `OGG-15114 Credential store altered`; "Successfully logged into database"; `OGG-08100 Checkpoint table ggadmin.ggs_checkpoint exists` | |
| 7 | Re-run `goldengate_install.yml` | `ok=14 changed=0 failed=0` | |
| 8 | Re-run `goldengate_deploy.yml` | `ok=8 changed=0 failed=0` | |
| 9 | Re-run `site.yml` | `ok=19 changed=0 failed=0` | |

The four playbooks took about 7 minutes 15 seconds in total, from a machine with no PostgreSQL or GoldenGate to a running deployment. The three re-runs changed nothing. The terminal recording and Ansible log are kept privately. A check for password values found none: the Ansible log had no matches, and the 12 matches in the recording were all password prompts (input not echoed) or the `{{ pg_ggadmin_password }}` reference on the command line.

Steps 5 and 6 are still manual. They are next to be automated, using the same REST call that worked here.

## Evidence log

| Check | Expected | Result | Evidence |
|---|---|---|---|
| Playbook first run | Installs and configures | `ok=18 changed=6 failed=0`: SCRAM set on both local `pg_hba.conf` lines, PostgreSQL reloaded, SQL copied, `ggadmin` and `ggtarget` created | 2026-12-12, AppStream PostgreSQL 16.16, run locally on `pgtarget` |
| Playbook second run | `changed=0` | `ok=17 changed=0 failed=0` | 2026-12-12, same host |
| Objects created | `ggadmin` role, `ggtarget` database, `ggadmin` and `hola` schemas, `hola.test1` | All present. `ggadmin` has CONNECT; both schemas owned by `ggadmin`; `hola.test1` has `id numeric NOT NULL` primary key and `name varchar(50)`, matching `DESC HOLA.TEST1` in PRODBHR | 2026-12-12, `\du`, `\l`, `\dn`, `\d hola.test1` |
| Password login over TCP | `ggadmin` connects with SCRAM | Connected to 127.0.0.1 as `ggadmin`, PostgreSQL 16.16 | 2026-12-12, `psql -h 127.0.0.1 -U ggadmin -d ggtarget` |
| GoldenGate for PostgreSQL silent install, first run | Installs the software as `oracle` | Zip SHA-256 matched the manifest; installer reported "The installation of Oracle GoldenGate Services for PostgreSQL was successful" and "Successfully Setup Software"; prerequisite checks passed (temp 57,744 MB, swap 2,091 MB); `orainstRoot.sh` ran as root; `oggca.sh` present in `/u01/app/ogg_pg`. Final run `ok=15 changed=2 failed=0` | 2026-12-13, `goldengate_install.yml` run locally on `pgtarget` |
| GoldenGate install second run | `changed=0` | `ok=14 changed=0 failed=0` | 2026-12-13, same host |
| Inventory registered | `/etc/oraInst.loc` points at the shared inventory | `inventory_loc=/u01/app/oraInventory`, `inst_group=oinstall` | 2026-12-13, `cat /etc/oraInst.loc` |
| ODBC DSN written by `site.yml` | `odbc.ini` with `GGTARGET` pointing at the shipped DataDirect driver | `ok=19 changed=1 failed=0 skipped=3` (only the ODBC task changed; the 3 skips are the PGDG and firewall tasks, off by design). File has `Driver=/u01/app/ogg_pg/datadirect/lib/ggpsql25.so`, `Database=ggtarget`, `HostName=localhost`, `PortNumber=5432` | 2026-12-13, `site.yml` on `pgtarget`, `cat /u01/app/ogg_pg/odbc.ini` |
| First `goldengate_deploy.yml` run (failed, rolled back) | Deployment created | All create steps succeeded (start and verify Service Manager, add admin user, install plugin service, create and verify `PG_DEP`). The final "register Service Manager as a system service" step stops the deployment first; Distribution and Receiver took longer than the 20-second stop timeout, so `oggca` rolled back (`INS-85038`). Fix: `REGISTER_SERVICEMANAGER_AS_A_SERVICE=false`, start-at-boot handled separately; playbook now also fails on `[FATAL]` even when `oggca` exits 0. Response file was deleted as designed | 2026-12-13, `OGGCAConfigActions2026-12-13_07-10-54AM`, `ServiceManager.log` |
| `goldengate_deploy.yml` after the fix | Service Manager and `PG_DEP` created silently | Leftover processes stopped and the half-built folders removed first (a stray `AIService` had recreated `ServiceManager/var`, giving `INS-85050` on the retry). Then `oggca` reported "Successfully Setup Software"; register step skipped as planned; response file deleted; ports 7850 to 7853 answered. `ok=12 changed=3 failed=0` | 2026-12-13, `pgtarget` |
| Deploy playbook second run | `changed=0` | `ok=8 changed=0 failed=0 skipped=6`: deployment found, `oggca` not re-run | 2026-12-13, same host |
| Services listening | All five on localhost only | `127.0.0.1:7850` ServiceManager, `:7851` adminsrvr, `:7852` distsrvr, `:7853` recvsrvr, `:7854` pmsrvr | 2026-12-13, `ss -ltnp` |
| `ODBCINI` on `PG_DEP` | Deployment services see the DSN file | Added `ODBCINI=/u01/app/ogg_pg/odbc.ini` under PG_DEP, Configuration. The first `DBLOGIN` failed with `IM002 ... Failed to open data source GGTARGET` because the running `adminsrvr` (started 07:32) had no `ODBCINI` in `/proc/<pid>/environ`; after restarting PG_DEP the new process had it | 2026-12-13, Service Manager console, `/proc/<pid>/environ` |
| Credential and `DBLOGIN` | `ggadmin` logs in through the `GGTARGET` DSN | `ALTER CREDENTIALSTORE ADD USER ggadmin@GGTARGET ALIAS PGTARGET DOMAIN OracleGoldenGate`: `OGG-15114 Credential store altered`. `DBLOGIN USERIDALIAS PGTARGET DOMAIN OracleGoldenGate`: "Successfully logged into database", prompt `PG_DEP as PGTARGET@ggtarget` | 2026-12-13, Admin Client 23.26.1.0.2 on `pgtarget` |
| Checkpoint table | Created by GoldenGate in the `ggadmin` schema | `ADD CHECKPOINTTABLE ggadmin.ggs_checkpoint` created `ggadmin.ggs_checkpoint` and `ggadmin.ggs_checkpoint_lox`, both owned by `ggadmin`; primary key `ggs_checkpoint_pkey (group_name, group_key)` | 2026-12-13, Admin Client, then `\dt ggadmin.*` and `\d ggadmin.ggs_checkpoint` in `psql` as `ggadmin` |
| Row count at instantiation SCN | PostgreSQL = Oracle | | |
| Insert 900301 | PASS on all three targets | | |
| Update 900301 | PASS on all three targets | | |
| Delete 900301 | PASS on all three targets | | |
| REPPGNEW stats | 1 insert, 1 update, 1 delete, 0 discards | | |
| Existing routes | REPNEW and REPMNEW running, zero lag | | |
