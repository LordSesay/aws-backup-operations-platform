resource "aws_sns_topic" "backup_alerts" {
  name = "aws-smart-backup-alerts"
}

resource "aws_sns_topic_subscription" "backup_alerts_email" {
  topic_arn = aws_sns_topic.backup_alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

output "sns_topic_arn" {
  value = aws_sns_topic.backup_alerts.arn
}