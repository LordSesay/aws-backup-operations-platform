# Current-state audit — 2026-09-14

## Scope and provenance

Audited the current local working tree, including existing uncommitted cleanup hardening and an untracked `infra/validation_target.tf`. Existing source changes, response files, state, and saved plans were preserved. This is a local code/configuration audit; no AWS query, apply, backup, deletion, or restore was executed.

## Exact verification results

- `.venv/Scripts/python.exe -m pytest tests/ -v`: **13 collected, 12 passed, 1 failed**, exit 1, 0.56 seconds. Python 3.12.4; pytest 9.1.1; pytest-mock 3.15.1.
- Failure: `test_expired_managed_snapshot_is_deleted` expected 1 deletion and received 0. The shared `snapshot()` fixture supplies `AutomatedBackup=true` but no `ManagedBy` tag. The pre-existing source change requires both tags. Tests were not changed to conceal the failing baseline.
- `terraform -chdir=infra fmt -recursive`: exit 0, no initial formatting changes reported.
- `terraform -chdir=infra validate`: exit 0, “The configuration is valid.” Existing local providers were sufficient; no initialization or apply was needed.

Validation covers local configuration structure and provider schemas, not AWS permissions, live resources, successful deployment, or recovery. The validation target is untracked and therefore may not exist in a fresh clone until separately reviewed and committed.

## Implemented versus tested

| Area | Implementation | Current test evidence / boundary |
|---|---|---|
| Discovery | Tag and running/stopped filters; explicit IDs also supported | Mocked filters and empty results covered; pagination not implemented |
| Snapshot creation | Per-volume requests and eight metadata tags | Multiple volumes, partial failure, and tag payloads covered; no completion waiter or data verification |
| Retention | Global age threshold plus automated/platform ownership tags | One failing ownership fixture; recent/unmanaged cases pass but do not fully establish the new ownership policy |
| Notifications | Success, partial failure, critical execution failure; missing SNS configuration skips delivery | Mocked subjects and SNS failure isolation; no delivery receipts |
| Metrics | `AWSBackupOperationsPlatform` namespace; matched/created/failed/deleted counts | Mocked values and failure isolation; no observed ingestion, dashboards, or alarms |
| Lambda | Default EC2 and cleanup routing; RDS/S3/full routes exist | No handler tests; response status 200 can contain operation failures in the body |
| Infrastructure | Lambda, IAM, EventBridge, SNS, optional local validation target | fmt/validate passed; no fresh plan or AWS inventory |
| RDS/S3 | Backup and restore methods; disabled schedules in Terraform | Expansion code; no current automated test coverage |

The suite uses `Mock` clients and bypasses initialization in most tests. It is neither moto integration testing nor live AWS testing. The former README reference to `tests/test_local.py` pointed to a nonexistent file.

## Restore manager inspection

`restore_ec2_from_snapshot` describes a snapshot, registers an x86_64 HVM AMI with `/dev/sda1` as its single root device, waits for image availability, and calls `run_instances`. It returns success after the launch response.

Recovery limitations:

- It assumes the snapshot is a compatible bootable root volume. A generic data-volume snapshot is not established as bootable.
- It does not rebuild original multi-volume mappings, architecture/boot configuration, instance role, or the complete network configuration.
- It does not wait for instance health, mount recovered filesystems, compare known data, check application consistency, or measure recovery time.
- It has no rollback/cleanup of the registered AMI after a later failure.
- `validate_backup_integrity` checks snapshot state and reports encryption metadata for EC2/RDS; it does not validate content and is not called by the EC2 restore method.
- Terraform's Lambda role does not include the AMI registration and instance-launch permissions this separate method needs; Lambda has no restore route.
- RDS restore returns while restoration is in progress. S3 restore can return `success=True` with failed objects. Neither proves recovery.

Conclusion: restore orchestration is implemented, but recovery remains untested and unobserved.

## Historical deployment artifacts

Local files were inspected without publishing raw state or account information:

| Artifact | Observation | Limit |
|---|---|---|
| `response.json` | HTTP-style 200 body with one instance/volume/snapshot result and no failures | No invocation timestamp, request ID, snapshot completion, or content validation |
| `cleanup-response.json` | HTTP-style 200 body with zero deletions | No evidence of actual expired-snapshot deletion |
| `infra/terraform.tfstate` | Serial 209, zero resource entries | Consistent with removal from state; not proof that AWS is empty |
| `infra/terraform.tfstate.backup` | Serial 184, 24 resource entries, including data sources | Historical local state, not current deployment inventory |
| Saved `.tfplan` files | Present locally, including a destroy plan | Presence of a plan does not establish execution |

These artifacts have local July 29 modification dates, which are filesystem metadata rather than authenticated execution timestamps. They are local/untracked or ignored evidence and may not accompany a clone. No dated, portable CloudWatch/SNS/restore evidence was found in the documentation. Do not describe Phase 1 as currently deployed based on these files.

## Documentation changes

Reframed README as Implemented → Tested → Deployed / Observed → Remaining, corrected clone references and the Lambda entrypoint, removed unsupported security/deployment guarantees and nonexistent test instructions, and marked older architecture/setup material as reference rather than execution evidence. Terraform name defaults/examples now use the repository identity. Existing deployments need a fresh plan to assess resource renaming/replacement; no state or physical resource was renamed.

## Next work and AWS exercise

First reconcile the cleanup fixture with the two-tag ownership rule and add cases for missing/wrong ownership and non-automated snapshots. Preserve the source hardening. Separately address cleanup exceptions that currently only log and return a count, discovery pagination, and asynchronous snapshot completion semantics.

Then prepare a controlled EBS data-volume restore drill:

1. Define an isolated test instance/volume, region/AZ, scoped permissions, resource tags, cost/time limit, and cleanup ownership.
2. Write known files and record hashes; flush/quiesce writes and capture the backup start time.
3. Exercise backup creation and wait for the selected snapshot to complete; record IDs and completion time.
4. Create a new volume from that snapshot in the inspection instance's AZ; wait, attach, and inspect it without overwriting the source.
5. Mount safely, verify expected files and hashes, and record elapsed recovery time and failure points.
6. Retain sanitized command/output evidence and verify teardown of drill resources, snapshots, and any AMIs.

This drill requires a volume-restore procedure; do not substitute the current single-root AMI method for arbitrary data-volume recovery. No drill was started during this audit. RDS/S3 coverage, cross-region replication, compliance reporting, and production observability remain expansion or verification work.
