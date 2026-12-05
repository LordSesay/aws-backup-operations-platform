"""Behavior tests for the active AWS Backup Operations Platform workflows."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backup_manager import BackupManager


def ec2_instance(
    instance_id: str,
    volume_ids: list[str],
    state: str = "running",
) -> dict:
    """Build the subset of an EC2 instance response used by BackupManager."""
    return {
        "InstanceId": instance_id,
        "State": {"Name": state},
        "BlockDeviceMappings": [
            {"Ebs": {"VolumeId": volume_id}}
            for volume_id in volume_ids
        ],
    }


def describe_response(*instances: dict) -> dict:
    return {"Reservations": [{"Instances": list(instances)}]}


def snapshot(
    snapshot_id: str,
    age_days: int,
    automated: bool = True,
    managed_by: str | None = "aws-backup-operations-platform",
) -> dict:
    tags = []
    if automated:
        tags.append({"Key": "AutomatedBackup", "Value": "true"})
    if managed_by is not None:
        tags.append({"Key": "ManagedBy", "Value": managed_by})

    return {
        "SnapshotId": snapshot_id,
        "StartTime": datetime.now(timezone.utc) - timedelta(days=age_days),
        "Tags": tags,
    }


@pytest.fixture
def manager() -> BackupManager:
    """Construct a manager with isolated AWS clients and no network access."""
    backup_manager = BackupManager.__new__(BackupManager)
    backup_manager.region = "us-east-1"
    backup_manager.retention_days = 30
    backup_manager.sns_topic_arn = (
        "arn:aws:sns:us-east-1:111122223333:backup-alerts"
    )
    backup_manager.ec2 = Mock()
    backup_manager.rds = Mock()
    backup_manager.s3 = Mock()
    backup_manager.sns = Mock()
    backup_manager.cloudwatch = Mock()
    return backup_manager


def metric_values(manager: BackupManager) -> dict[str, float]:
    return {
        metric_call.kwargs["MetricData"][0]["MetricName"]:
            metric_call.kwargs["MetricData"][0]["Value"]
        for metric_call in manager.cloudwatch.put_metric_data.call_args_list
    }


def test_backup_discovery_uses_tag_policy_and_supported_states(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-running", ["vol-running"]),
        ec2_instance("i-stopped", ["vol-stopped"], state="stopped"),
    )
    manager.ec2.create_snapshot.side_effect = [
        {"SnapshotId": "snap-running"},
        {"SnapshotId": "snap-stopped"},
    ]

    result = manager.backup_ec2_instances()

    manager.ec2.describe_instances.assert_called_once_with(Filters=[
        {"Name": "tag:backup", "Values": ["true"]},
        {
            "Name": "instance-state-name",
            "Values": ["running", "stopped"],
        },
    ])
    assert [item["instance_id"] for item in result["success"]] == [
        "i-running",
        "i-stopped",
    ]
    assert result["failed"] == []
    assert metric_values(manager) == {
        "InstancesMatched": 2,
        "SnapshotsCreated": 2,
        "SnapshotsFailed": 0,
    }


def test_empty_discovery_is_a_successful_noop(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response()

    result = manager.backup_ec2_instances()

    assert result == {"success": [], "failed": []}
    manager.ec2.create_snapshot.assert_not_called()
    assert metric_values(manager) == {
        "InstancesMatched": 0,
        "SnapshotsCreated": 0,
        "SnapshotsFailed": 0,
    }
    assert manager.sns.publish.call_args.kwargs["Subject"] == (
        "[OK] EC2 Backup Completed"
    )


def test_all_attached_volumes_are_attempted(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-multi", ["vol-one", "vol-two"]),
    )
    manager.ec2.create_snapshot.side_effect = [
        {"SnapshotId": "snap-one"},
        {"SnapshotId": "snap-two"},
    ]

    result = manager.backup_ec2_instances()

    assert [item["volume_id"] for item in result["success"]] == [
        "vol-one",
        "vol-two",
    ]
    assert manager.ec2.create_snapshot.call_count == 2


def test_one_volume_failure_does_not_stop_the_next_volume(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-partial", ["vol-failed", "vol-healthy"]),
    )
    manager.ec2.create_snapshot.side_effect = [
        RuntimeError("injected snapshot failure"),
        {"SnapshotId": "snap-healthy"},
    ]

    result = manager.backup_ec2_instances()

    assert manager.ec2.create_snapshot.call_count == 2
    assert result["success"] == [{
        "instance_id": "i-partial",
        "volume_id": "vol-healthy",
        "snapshot_id": "snap-healthy",
    }]
    assert result["failed"] == [{
        "instance_id": "i-partial",
        "volume_id": "vol-failed",
        "error": "injected snapshot failure",
    }]
    assert manager.sns.publish.call_args.kwargs["Subject"] == (
        "[ALERT] EC2 Backup Partial Failure"
    )


def test_snapshot_description_and_tags_follow_platform_standard(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-tagged", ["vol-tagged"]),
    )
    manager.ec2.create_snapshot.return_value = {"SnapshotId": "snap-tagged"}

    manager.backup_ec2_instances()

    create_request = manager.ec2.create_snapshot.call_args.kwargs
    create_request["Description"].encode("ascii")
    tags = {
        item["Key"]: item["Value"]
        for item in create_request["TagSpecifications"][0]["Tags"]
    }

    assert set(tags) == {
        "Name",
        "InstanceId",
        "VolumeId",
        "BackupDate",
        "AutomatedBackup",
        "BackupFrequency",
        "RetentionDays",
        "ManagedBy",
    }
    assert tags["Name"] == "backup-i-tagged-vol-tagged"
    assert tags["InstanceId"] == "i-tagged"
    assert tags["VolumeId"] == "vol-tagged"
    assert tags["AutomatedBackup"] == "true"
    assert tags["BackupFrequency"] == "daily"
    assert tags["RetentionDays"] == "30"
    assert tags["ManagedBy"] == "aws-backup-operations-platform"
    datetime.fromisoformat(tags["BackupDate"])


def test_metric_failure_does_not_fail_snapshot_creation(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-metric", ["vol-metric"]),
    )
    manager.ec2.create_snapshot.return_value = {"SnapshotId": "snap-metric"}
    manager.cloudwatch.put_metric_data.side_effect = PermissionError(
        "metrics denied"
    )

    result = manager.backup_ec2_instances()

    assert len(result["success"]) == 1
    assert result["failed"] == []
    assert manager.cloudwatch.put_metric_data.call_count == 3


def test_sns_failure_does_not_fail_snapshot_creation(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-sns", ["vol-sns"]),
    )
    manager.ec2.create_snapshot.return_value = {"SnapshotId": "snap-sns"}
    manager.sns.publish.side_effect = PermissionError("SNS denied")

    result = manager.backup_ec2_instances()

    assert len(result["success"]) == 1
    assert result["failed"] == []


def test_execution_failure_sends_critical_notification(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_instances.side_effect = RuntimeError(
        "discovery failed"
    )

    result = manager.backup_ec2_instances()

    assert result["success"] == []
    assert result["failed"] == [{"error": "discovery failed"}]
    assert manager.sns.publish.call_args.kwargs["Subject"] == (
        "[CRITICAL] EC2 Backup Execution Failed"
    )


def test_recent_managed_snapshot_is_not_deleted(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_snapshots.return_value = {
        "Snapshots": [snapshot("snap-recent", age_days=1)],
    }

    result = manager.cleanup_old_backups()

    assert result == {"ec2_snapshots_deleted": 0}
    manager.ec2.delete_snapshot.assert_not_called()
    assert metric_values(manager)["SnapshotsDeleted"] == 0


def test_expired_managed_snapshot_is_deleted(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_snapshots.return_value = {
        "Snapshots": [snapshot("snap-expired", age_days=31)],
    }

    result = manager.cleanup_old_backups()

    assert result == {"ec2_snapshots_deleted": 1}
    manager.ec2.delete_snapshot.assert_called_once_with(
        SnapshotId="snap-expired"
    )
    assert manager.sns.publish.call_args.kwargs["Subject"] == (
        "[OK] Retention Cleanup Completed"
    )


def test_unmanaged_snapshot_is_never_deleted(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_snapshots.return_value = {
        "Snapshots": [
            snapshot("snap-unmanaged", age_days=90, automated=False),
        ],
    }

    result = manager.cleanup_old_backups()

    assert result == {"ec2_snapshots_deleted": 0}
    manager.ec2.delete_snapshot.assert_not_called()


@pytest.mark.parametrize("managed_by", [None, "another-platform"])
def test_retention_does_not_delete_another_platforms_automated_snapshot(
    manager: BackupManager, managed_by: str | None,
) -> None:
    manager.ec2.describe_snapshots.return_value = {
        "Snapshots": [snapshot("snap-foreign", age_days=90, managed_by=managed_by)],
    }

    assert manager.cleanup_old_backups() == {"ec2_snapshots_deleted": 0}
    manager.ec2.delete_snapshot.assert_not_called()


def test_active_cleanup_does_not_call_rds(
    manager: BackupManager,
) -> None:
    manager.ec2.describe_snapshots.return_value = {"Snapshots": []}

    manager.cleanup_old_backups()

    manager.rds.describe_db_snapshots.assert_not_called()


def test_configured_bucket_avoids_unnecessary_sts_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BACKUP_BUCKET", "configured-backup-bucket")
    client_factory = Mock(return_value=Mock())
    account_lookup = Mock(
        side_effect=AssertionError("STS should not be called")
    )
    monkeypatch.setattr("backup_manager.boto3.client", client_factory)
    monkeypatch.setattr(BackupManager, "_get_account_id", account_lookup)

    manager = BackupManager()

    assert manager.backup_bucket == "configured-backup-bucket"
    account_lookup.assert_not_called()


def test_deployed_lambda_entrypoint_routes_ec2_and_serializes_result(
    manager: BackupManager, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from lambda_handler import lambda_handler

    monkeypatch.setattr("lambda_handler.BackupManager", lambda: manager)
    manager.ec2.describe_instances.return_value = describe_response(
        ec2_instance("i-drill", ["vol-drill"]),
    )
    manager.ec2.create_snapshot.return_value = {"SnapshotId": "snap-drill"}

    response = lambda_handler({"backup_type": "ec2"}, None)

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {
        "success": [{"instance_id": "i-drill", "volume_id": "vol-drill",
                     "snapshot_id": "snap-drill"}],
        "failed": [],
    }
