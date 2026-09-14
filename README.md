# AWS Backup Operations Platform

An event-driven AWS backup operations platform focused first on reliable EC2/EBS backup, retention, failure handling, and restore readiness.

This flagship addresses inconsistent backups, unmanaged snapshot retention, and failures that otherwise go unnoticed. RDS and S3 are expansion tracks. Implementation is distinguished from test coverage and observed recovery throughout this document.

## Implemented

- **EC2/EBS backup:** discovers running or stopped instances tagged `backup=true`, requests snapshots for attached EBS volumes, and tags them with instance, volume, date, retention, and platform metadata. A volume failure does not stop subsequent volumes.
- **Retention:** the current working tree deletes expired snapshots only when both `AutomatedBackup=true` and `ManagedBy=aws-backup-operations-platform` match. Retention uses the configured global day threshold, not each snapshot's `RetentionDays` tag.
- **Notifications and metrics:** SNS success, partial-failure, and execution-failure paths; custom CloudWatch count publishing; logging. These code paths do not establish alert delivery or operational monitoring in AWS.
- **Lambda routing:** `ec2` (default, including unknown types), `cleanup`, and expansion routes `rds`, `s3`, and `full`. The packaged handler is `lambda_handler.lambda_handler`. `full` invokes expansion modules too.
- **Terraform definitions:** Lambda, EventBridge rules/targets/permissions, IAM, and SNS. EC2 and cleanup schedules are enabled in configuration; RDS and S3 schedules are disabled. A local, untracked validation-target definition is also present.
- **Restore logic:** EC2 snapshot-to-AMI registration and instance launch, backup listing, and snapshot-state checks. This is restore readiness code, not verified recovery. RDS and S3 restore methods are unverified expansion code.
- **Status tooling:** `scripts/check_backup_status.py` implements operational queries; its output was not exercised against AWS in this audit.

```text
EventBridge schedule -> Lambda -> tagged EC2 discovery -> EBS snapshot requests
                             |-> retention cleanup
                             |-> SNS publication / CloudWatch metrics and logs

Separate RestoreManager -> snapshot -> AMI -> instance launch
                                           (data recovery not yet verified)
```

Snapshot creation success means the API returned a snapshot ID; the backup workflow does not wait for completion or verify data consistency. The restore path assumes a bootable x86_64 root snapshot and does not reconstruct a multi-volume instance.

## Tested

Audit date: **2026-09-14**. See the [dated evidence and limitations](docs/current-state-audit-2026-09-14.md).

| Check | Observed result |
|---|---|
| Current pytest suite | **12 passed, 1 failed; 13 collected** |
| `terraform -chdir=infra fmt -recursive` | Passed; no formatting changes reported |
| `terraform -chdir=infra validate` | Passed using locally installed providers |

Tests use `unittest.mock` AWS clients, not live AWS or moto integration. They cover discovery filters, empty discovery, multiple volumes, partial failures, tagging, metric/SNS failure isolation, critical notifications, cleanup behavior, and avoiding unnecessary STS lookup.

The failing expired-snapshot test predates the working-tree ownership hardening: its fixture omits `ManagedBy`, so cleanup correctly leaves it untouched under the current policy. The suite remains red; fixing the fixture and adding explicit foreign/missing-owner protection cases is remaining work. No tests currently prove restore behavior, Lambda routing, actual AWS permissions, snapshot completion, or recovery integrity.

## Deployed / Observed

**Current AWS deployment is not verified.** No AWS calls or infrastructure apply were performed during this audit.

Local artifacts support a narrower historical statement:

- `response.json` records a successful handler response with one instance, volume, and snapshot ID. It lacks request provenance and completion/data checks.
- `cleanup-response.json` records zero snapshots deleted; it does not prove deletion of an expired snapshot.
- Local Terraform state at serial 209 contains **zero resources**; its backup at serial 184 contains **24 resource entries** (including data sources). This is historical state evidence, not a fresh AWS inventory.

There is no checked-in restore drill, verified recovery time, CloudWatch observation, or SNS receipt establishing end-to-end recovery or production observability. Earlier deployment language has therefore been replaced with these explicit boundaries.

## Remaining

1. Reconcile cleanup tests with the current ownership policy and test protection of foreign or missing ownership tags.
2. Add restore and Lambda routing coverage; address discovery pagination, snapshot completion checks, and cleanup failure reporting.
3. Run a controlled EBS restore drill with known data, checksums, completion waits, recovery timing, and resource cleanup evidence.
4. Verify actual deployment, IAM behavior, scheduled execution, metric ingestion, and SNS delivery. Define and exercise production alarms and failure handling.
5. Develop RDS backup, S3 backup, cross-region replication, and compliance reporting as expansion tracks. Existing RDS/S3 methods do not establish supported production workflows.

The next AWS exercise should be the controlled restore drill, after the cleanup test mismatch and a reviewable drill procedure are addressed. A data-volume drill should use volume restoration and inspection; the current AMI-based method is not a generic data-volume recovery tool.

## Local setup and verification

Use Python 3.11+ (Terraform selects Python 3.11 for Lambda; this audit used Python 3.12.4) and Terraform >= 1.5.

```bash
git clone https://github.com/LordSesay/aws-backup-operations-platform.git
cd aws-backup-operations-platform
python -m venv .venv
# Activate the virtual environment for your shell.
python -m pip install -r requirements.txt
python -m pytest tests/ -v
terraform -chdir=infra init -backend=false
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
```

These Terraform checks do not deploy resources. For a later deployment, copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars`, configure actual values, and review a fresh plan. The Lambda name default now matches the repository identity; existing installations should review name changes and resulting replacements before applying. Saved plans predate this audit and are not current review evidence.

| Configuration | Meaning |
|---|---|
| `AWS_REGION` | SDK region, default `us-east-1` |
| `BACKUP_BUCKET` | Expansion bucket; when absent the manager derives a name using STS |
| `SNS_TOPIC_ARN` | Notification destination; absent configuration skips publication |
| `BACKUP_RETENTION_DAYS` | Global retention threshold, default 30 |
| `enable_validation_target` | Required by the local validation-target definition; explicitly choose false unless preparing a drill |

The code reads process environment variables; copying `.env.example` alone does not load them. Terraform supplies the configured bucket, SNS topic, and retention values to Lambda.

## Source map

- `src/backup_manager.py`: primary backup/cleanup and expansion methods.
- `src/restore_manager.py`: separate recovery orchestration and metadata checks.
- `src/lambda_handler.py`: event routing.
- `infra/`: infrastructure definitions; validation is not deployment evidence.
- `tests/test_backup_pipeline.py`: current mocked behavior suite.
- `docs/ARCHITECTURE.md` and `docs/SETUP_GUIDE.md`: design/reference material; consult the dated audit for current evidence.

IAM includes wildcard resource grants and is not demonstrated least privilege. The backup code does not enforce encryption for every source volume, and this Terraform configuration does not provision a CloudTrail trail. Security guarantees require separate verification.

MIT License — see [LICENSE](LICENSE).
