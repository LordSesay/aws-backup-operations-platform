# EC2/EBS backup operations runbook

## Intended outcome

A tagged sandbox EC2 workload produces one completed EBS snapshot per attached
volume; the operator can identify each snapshot, observe failures, and recover a
known test file to a separate host. An accepted snapshot request is **not** a
completed backup, and a completed snapshot is **not** a verified restore.

## Start here: local verification, no AWS credentials

Use Python 3.11 (matches Lambda), a shell and Terraform 1.7+ for mock-provider tests.

```bash
git clone https://github.com/LordSesay/aws-backup-operations-platform.git
cd aws-backup-operations-platform
# To review this cleanup before it is merged:
git switch dot/runbook-cleanup

python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
AWS_EC2_METADATA_DISABLED=true python -m pytest -q
terraform -chdir=infra fmt -recursive -check -diff
terraform -chdir=infra init -backend=false -lockfile=readonly -input=false
terraform -chdir=infra validate
terraform -chdir=infra test
```

Expected: Python tests pass, including the Lambda entry point, discovery and tag
construction, partial failure reporting, metrics/notification failures and
retention decisions. Terraform validation checks configuration against installed
provider schemas, and Terraform tests mock AWS while verifying default and
opt-in schedule state. Neither exercises permissions or deploys. Python tests mock AWS
clients. Remove the disposable checkout or its generated local artifacts when
finished; do not remove `infra/.terraform.lock.hcl`.

## AWS gate: plan only until the account and deletion scope are approved

Use a disposable AWS account/region, authorized deploy identity, isolated EC2
test instance and SNS mailbox you control. Confirm the account with
`aws sts get-caller-identity` and set the region explicitly. Make values from
`infra/terraform.tfvars.example` local-only. The Terraform stack defines the
EC2 schedule at 02:00 UTC. Scheduled retention cleanup at 04:00 UTC is
**disabled by default** (`enable_retention_cleanup = false`); leave it off for
the backup/restore drill. RDS and S3 schedules are also disabled. Manual
`cleanup` or `full` events can still delete snapshots. Cleanup targets self-owned
EBS snapshots carrying both `AutomatedBackup=true` and
`ManagedBy=aws-backup-operations-platform` past the configured age (30 days by
default). Older snapshots missing the ownership tag are skipped, and the last
good snapshot is not protected automatically. Review candidates and retention
requirements before enabling or manually invoking cleanup. The legacy deployment
script is not a supported alternative. Keep plans and state private.

## Authorized sandbox backup drill

1. Deploy only the reviewed sandbox plan. Confirm the SNS subscription and note
   the function name from `terraform -chdir=infra output -raw lambda_function_name`.
2. Prepare a small test volume with a marker file and save its SHA-256 separately.
   Use only a controlled source instance. Check connected volumes and tag that
   instance `backup=true`; inventory any other matching instances first.
3. Invoke the EC2 event fixture, not `full` or `cleanup`:
   ```bash
   FUNCTION=$(terraform -chdir=infra output -raw lambda_function_name)
   aws lambda invoke --function-name "$FUNCTION" \
     --cli-binary-format raw-in-base64-out \
     --payload fileb://tests/events/event_ec2_backup.json /tmp/backup-response.json
   jq '.body | fromjson' /tmp/backup-response.json
   ```
4. Pass only if each expected volume appears with a snapshot ID, `failed` is empty,
   and every snapshot reaches `completed` in EC2. Check source volume, timestamps,
   `InstanceId`, `VolumeId`, `AutomatedBackup`, `ManagedBy` and actual encryption.
   Look in `/aws/lambda/<function-name>` and the
   `AWSBackupOperationsPlatform` metric namespace (`InstancesMatched`,
   `SnapshotsCreated`, `SnapshotsFailed`). A Lambda status 200 or an SNS success
   message alone is not proof. Zero matches is a clean no-op, not a backup passed.
5. If validating the schedule, let the EventBridge rule invoke once and correlate
   the timestamp and Lambda request ID to completed snapshot IDs. Manual invoke
   alone does not prove scheduling.

## Authorized sandbox restore drill

Use a completed drill snapshot. Create a **new** EBS volume from it in the
isolated recovery host's Availability Zone. Attach it only to that host; verify
the device/partition before mounting read-only with options appropriate to its
filesystem. Read the marker, compare its SHA-256 to the pre-backup record, and
record elapsed recovery time. Do not overwrite or mount the source volume, and
do not infer application consistency or a multi-volume restore from this test.

The Python restore helper instead registers an x86_64 HVM AMI from a single
root snapshot and requests an instance launch. That path requires a compatible
root snapshot and separate network/boot checks; a launch response does not
prove instance health, correct data, or RTO/RPO. Do not use the helper on a
data-volume snapshot as a substitute for the drill above.

After capturing evidence, remove the drill-only tag and review scoped teardown
of the test volume, instance, snapshots, optional AMI and stack. Verify resource
IDs and owners against the drill record; retain anything required by the approved
retention policy. Never run the cleanup event as a teardown shortcut.

## Closeout evidence

Record commit SHA/time, target environment, test outcomes, source volume and
snapshot IDs, completion states, failure metrics/alert, restored volume ID,
expected/observed hash, elapsed time and cleanup proof. Mark each **local pass**,
**AWS pass**, **failed** or **unverified** separately.

Limits: EC2 discovery and cleanup are not paginated; snapshot creation is
per-volume without coordinated quiescing; encryption is inherited from the
source rather than forced; cleanup errors can be logged without a failing
handler response. RDS/S3 runtime, real SNS delivery, IAM acceptance, live
schedule, and AWS restore are not established by local verification.

### Verification of this cleanup

- Python 3.11.18: 16 tests passed with mock AWS clients.
- Terraform 1.13.3: recursive format check and Linux provider installation
  passed with the committed lock file; provider versions were not upgraded.
- Terraform schema validation and mock Terraform tests were not completed in
  the review environment: provider startup could not open its local Unix
  socket. Run them on an unrestricted development machine before planning
  a deployment.
- No AWS deployment, scheduled invocation, snapshot, SNS send, or restore
  was attempted during this cleanup.
