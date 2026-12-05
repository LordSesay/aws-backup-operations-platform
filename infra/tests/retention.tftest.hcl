mock_provider "aws" {}

variables {
  alert_email   = "operator@example.com"
  backup_bucket = "sandbox-backup-placeholder"
}

run "deletion_schedule_is_disabled_by_default" {
  command = plan

  assert {
    condition     = aws_cloudwatch_event_rule.cleanup_schedule.state == "DISABLED"
    error_message = "Retention cleanup must not be enabled without explicit opt-in."
  }

  assert {
    condition     = aws_cloudwatch_event_rule.ec2_backup_schedule.state == "ENABLED"
    error_message = "The EC2 backup schedule must remain enabled by default."
  }
}

run "deletion_schedule_requires_explicit_opt_in" {
  command = plan

  variables {
    enable_retention_cleanup = true
  }

  assert {
    condition     = aws_cloudwatch_event_rule.cleanup_schedule.state == "ENABLED"
    error_message = "Explicit opt-in must enable the retention schedule."
  }
}
