# Rebuild the PostgreSQL GoldenGate target from code

This is how I tear the target down and rebuild it from the playbooks in this folder, to prove the build is repeatable. Every command is here in order. Run them as root on the target VM unless a step says otherwise.

**Before every block, check the prompt shows the VM you mean.** On 2026-12-14 I ran commands on the wrong VM because I didn't check. `teardown.yml` now refuses to run unless you name the host.

## What is code and what is still manual

| Step | How |
|---|---|
| Remove everything | `ansible/teardown.yml` |
| PostgreSQL 16, `pg_hba`, role, database, schemas, `hola.test1` | `ansible/site.yml` |
| GoldenGate for PostgreSQL software | `ansible/goldengate_install.yml` |
| Service Manager and `PG_DEP` deployment | `ansible/goldengate_deploy.yml` |
| `odbc.ini` | `ansible/site.yml` (second run, after GoldenGate is installed) |
| `ODBCINI` on `PG_DEP`, restart, credential, `DBLOGIN`, checkpoint table | Manual (step 6) until a configure playbook exists |
| Start Service Manager at boot | Not done yet |
| Vault | By hand: secrets are never in Git |
| Installer zip | By hand from my software depot: installers are never in Git. The install playbook checks its SHA-256 |

## 1. Confirm the machine and take a snapshot

```bash
hostname; ip -4 addr | grep 192.168
```

Take a VirtualBox snapshot before tearing anything down, so you can go back.

## 2. Save the vault

`teardown.yml` doesn't touch the repo, but keep a copy outside it anyway:

```bash
cd /root/oracle-db-platform-automation/GoldenGate/postgresql-target/ansible
cp -p group_vars/pgtarget/vault.yml /root/vault.yml.keep
```

## 3. Tear down

```bash
ansible-playbook -i inventory.ini teardown.yml -e confirm_teardown=$(hostname)
```

Add `-e teardown_remove_user=true` to also remove the `oracle` user and `oinstall` group. Check it's clean:

```bash
rpm -q postgresql-server; ls /u01/app /u01/software /var/lib/pgsql 2>&1; ss -ltnp | grep -E '785|5432'
```

Expect: not installed, `/u01/app` empty, only the zip in `/u01/software`, no ports listening. Take a snapshot called `clean-teardown`.

## 4. Fresh code, collections, vault and inventory

```bash
rm -rf /root/oracle-db-platform-automation
git clone https://github.com/omoriwor-commits/oracle-db-platform-automation.git /root/oracle-db-platform-automation
cd /root/oracle-db-platform-automation/GoldenGate/postgresql-target/ansible
ansible-galaxy collection install -r requirements.yml
cp -p /root/vault.yml.keep group_vars/pgtarget/vault.yml
cat > inventory.ini <<'EOF'
[pgtarget]
pgtarget01 ansible_connection=local ansible_python_interpreter=/usr/bin/python3
EOF
ansible-vault view group_vars/pgtarget/vault.yml | sed -E 's/:.*/: <hidden>/'
```

The vault needs `pg_ggadmin_password`, and `ogg_pg_admin_password` for the deployment. If it only has the first, add `-e 'ogg_pg_admin_password={{ pg_ggadmin_password }}'` to the deploy command.

If the installer zip isn't in `/u01/software` (a brand-new VM), copy it in and check it:

```bash
mkdir -p /u01/software
sha256sum /u01/software/V1054822-01.zip   # must match ogg_pg_zip_sha256 in group_vars/pgtarget/main.yml
```

## 5. Run the playbooks, each one twice

The second run of each must show `changed=0`. `time` prints how long each run took.

```bash
time ansible-playbook -i inventory.ini site.yml --ask-vault-pass
time ansible-playbook -i inventory.ini site.yml --ask-vault-pass
runuser -u postgres -- psql -c '\du' -c '\l'

time ansible-playbook -i inventory.ini goldengate_install.yml --ask-vault-pass
time ansible-playbook -i inventory.ini goldengate_install.yml --ask-vault-pass

time ansible-playbook -i inventory.ini goldengate_deploy.yml --ask-vault-pass
time ansible-playbook -i inventory.ini goldengate_deploy.yml --ask-vault-pass
ss -ltnp | grep 785

time ansible-playbook -i inventory.ini site.yml --ask-vault-pass   # now writes odbc.ini: changed=1
cat /u01/app/ogg_pg/odbc.ini
```

## 6. Finish the configuration (manual for now)

**6a. Tunnel to the web console** (Windows PowerShell; use local ports that don't clash with other tunnels):

```powershell
ssh -N -L 17850:127.0.0.1:7850 -L 17851:127.0.0.1:7851 oracle@<target IP>
```

From the 32-bit "(x86)" PowerShell, use `C:\Windows\Sysnative\OpenSSH\ssh.exe` instead of `ssh`. Leave the window open; `netstat -ano | findstr 17850` should show `LISTENING`.

**6b. Add `ODBCINI`:** open `http://localhost:17850`, sign in as `oggadmin`, go to PG_DEP, Configuration, **+** next to Environment Variables: `ODBCINI` = `/u01/app/ogg_pg/odbc.ini`, Submit.

**6c. Restart `PG_DEP`** so the services pick it up (as `oracle`; each `curl` asks for the `oggadmin` password):

```bash
curl -s -u oggadmin -X PATCH -H 'Content-Type: application/json' -d '{"status":"stopped"}' http://127.0.0.1:7850/services/v2/deployments/PG_DEP | head -c 300; echo
pgrep -a -x adminsrvr; pgrep -a -x distsrvr; pgrep -a -x recvsrvr; pgrep -a -x pmsrvr   # repeat until empty
curl -s -u oggadmin -X PATCH -H 'Content-Type: application/json' -d '{"status":"running"}' http://127.0.0.1:7850/services/v2/deployments/PG_DEP | head -c 300; echo
for pid in $(pgrep -x adminsrvr); do tr '\0' '\n' < /proc/$pid/environ | grep '^ODBCINI='; done
```

The last line must print `ODBCINI=/u01/app/ogg_pg/odbc.ini`. Without it, `DBLOGIN` fails with `IM002 ... Failed to open data source GGTARGET`.

**6d. Credential, login test and checkpoint table** (as `oracle`):

```bash
/u01/app/ogg_pg/bin/adminclient
```

```
CONNECT http://127.0.0.1:7850 DEPLOYMENT PG_DEP AS oggadmin
ALTER CREDENTIALSTORE ADD USER ggadmin@GGTARGET ALIAS PGTARGET DOMAIN OracleGoldenGate
DBLOGIN USERIDALIAS PGTARGET DOMAIN OracleGoldenGate
ADD CHECKPOINTTABLE ggadmin.ggs_checkpoint
INFO CHECKPOINTTABLE ggadmin.ggs_checkpoint
EXIT
```

Expect `OGG-15114 Credential store altered` and "Successfully logged into database".

## 7. Final checks

```bash
psql -h 127.0.0.1 -U ggadmin -d ggtarget -c '\dt ggadmin.*' -c '\d hola.test1'
ss -ltnp | grep 785
```

## Rules for a fair test

- No hand fixes outside step 6. If a playbook fails, fix it in Git, go back to the `clean-teardown` snapshot and start again at step 4.
- Record each run's `changed` count and time in the log below.

## Rebuild log

### 2026-12-14, teardown and rebuild on `pgrebuild` (VirtualBox clone, 192.168.4.116)

Teardown done by hand with the commands that became `teardown.yml`. The `oracle` user was kept because I was logged in as `oracle`.

| Run | Result | Time |
|---|---|---|
| `site.yml` #1 | ok=19 changed=10 failed=0 skipped=4 | 1m10s |
| `goldengate_install.yml` #2 | ok=14 changed=0 failed=0 skipped=2 | 0m34s |
| `goldengate_deploy.yml` #2 | ok=8 changed=0 failed=0 skipped=6; ports 7850 to 7854 listening on localhost | 0m20s |
| `site.yml` #3 (after install) | ok=19 changed=1 failed=0 skipped=3; `odbc.ini` written | 1m38s |
| Step 6 | In progress | |
