# AWS Backup Operations Platform

This project automates tag-scoped EBS snapshot requests for EC2 instances and
gives an operator evidence to verify backup and recovery. **Its operating scope
is EC2/EBS.** RDS and S3 code paths are expansion work, not validated services.

**Start here: [Operator runbook](RUNBOOK.md).** It explains what to run locally,
what a successful sandbox drill looks like, and where the evidence stops.

```text
EventBridge → Lambda → EC2/EBS snapshots
                 ├── CloudWatch logs and custom metrics
                 └── SNS alerts
```

- `src/backup_manager.py`: snapshot discovery, requests, retention and reporting.
- `src/lambda_handler.py`: deployed entry point and event routing.
- `src/restore_manager.py`: experimental restore helpers, not proof of recovery.
- `infra/`: Terraform for Lambda, EventBridge, IAM and SNS.
- `tests/`: mock-backed behavior tests and sample Lambda events.

The [architecture notes](docs/ARCHITECTURE.md) and
[original setup notes](docs/SETUP_GUIDE.md) are supplementary. Use the runbook
for current commands. Do not use the legacy `scripts/deploy.sh`: it refers to
inactive packaging and policy paths. A historic deployment claim does not
establish the current AWS state.

[MIT license](LICENSE)
