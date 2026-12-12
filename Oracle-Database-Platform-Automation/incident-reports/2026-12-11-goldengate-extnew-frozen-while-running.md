# Incident — December 11, 2026: EXTNEW showed RUNNING but had stopped capturing

**Summary:** My Integrated Extract EXTNEW reported `RUNNING`, but it hadn't read any redo for about 22 hours or updated its checkpoint for 6. Nothing new was reaching Oracle 26ai or SQL Server. I proved the database side was healthy and the redo Extract needed was still on disk, then recovered it with `KILL EXTRACT` and `START EXTRACT`, so it restarted from its own checkpoint instead of skipping ahead. I didn't reset the checkpoint or re-register Extract.

Historical commands here are evidence, not instructions to repeat. No raw screenshots or connection details are published.

## What I saw

`INFO EXTRACT EXTNEW, SHOWCH` on the hub (DEP1), 2026-12-11 around 15:40 Central:

| Field | Value | What it means |
|---|---|---|
| Status | `RUNNING` | The process existed, so the status alone looked healthy |
| Checkpoint lag | `16:30:55 (updated 06:06:04 ago)` | Extract normally updates its checkpoint every few seconds, even when idle. Six hours without an update meant it had stopped working |
| Log read checkpoint | 2026-12-10 17:04:11, SCN 20223066 | No redo read since the previous evening |
| Recovery checkpoint | SCN 20223062 | Where a restart would resume |
| Write checkpoint | `xn` sequence 3, RBA 3038, last update 2026-12-11 09:35:06 | Nothing new written to the trail since my switchback validation |

## Diagnosis

I checked the source before touching Extract, so I'd only restart it once I knew a restart was safe.

| Check | Result | Conclusion |
|---|---|---|
| `v$database` on PRODB | PRODB, `READ WRITE`, `PRIMARY` | The source was open and primary |
| `dba_capture` | `OGG$CAP_EXTNEW` `ENABLED`, no error message | The database side of the capture was registered and healthy |
| `v$archived_log` for SCN 20223062 | Sequence 294, in the FRA, not deleted | The redo Extract needed for a clean restart was still available |

So the fault was in the Extract process itself, not in the database or the redo.

## Recovery

1. Kept the `SHOWCH` output as evidence.
2. `KILL EXTRACT EXTNEW`. A frozen process often doesn't respond to a normal `STOP`.
3. `START EXTRACT EXTNEW`. Extract restarts from its recovery checkpoint (SCN 20223062), which is in archive sequence 294. I used no `BEGIN NOW`, no re-registration and no checkpoint reset.
4. Afterwards I stopped all groups cleanly while the lab was idle, to save memory for the new PostgreSQL VM.

## Likely cause (not proven)

The checkpoint stopped updating at 09:35:06 on December 11, while the lab had been left running overnight. The most likely cause is the host PC sleeping or a VM pausing, which freezes processes mid-step and drops their connections. I haven't proven this. The Windows event log for that time would confirm or rule it out.

## Lessons

- **`RUNNING` on its own proves nothing.** Check that "updated … ago" in `SHOWCH` is seconds, not hours.
- **Don't let the host sleep while the lab runs.** Otherwise stop the groups and shut the VMs down cleanly, in order: GoldenGate, targets, primary, then standby.
- **Check FRA space** whenever Extract has been stopped or stuck, because the archive logs it needs are kept until it reads them.

## Still open

- `OGG$CAP_EXTTEST` and `OGG$CAP_EXTCHECK` are still registered (disabled) from my old groups. Registered captures can hold archive logs and slowly fill the FRA. I'll unregister them once I'm sure I won't recover those groups.
- Post-restart `SHOWCH` output and a test row on both targets, to attach as recovery evidence.
- Confirming the cause from the Windows event log.
