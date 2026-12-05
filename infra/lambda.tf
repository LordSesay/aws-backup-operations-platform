data "archive_file" "backup_lambda_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  excludes    = ["__pycache__"]
  output_path = "${path.module}/backup_lambda.zip"
}

resource "aws_lambda_function" "backup_lambda" {
  function_name = var.lambda_function_name
  description   = "Event-driven EC2 smart backup function for EBS snapshots and retention cleanup"
  role          = aws_iam_role.lambda_exec_role.arn
  handler       = "lambda_handler.lambda_handler"
  runtime       = "python3.11"
  timeout       = 900
  memory_size   = 512

  filename         = data.archive_file.backup_lambda_zip.output_path
  source_code_hash = data.archive_file.backup_lambda_zip.output_base64sha256

  environment {
    variables = {
      BACKUP_BUCKET         = var.backup_bucket
      SNS_TOPIC_ARN         = aws_sns_topic.backup_alerts.arn
      BACKUP_RETENTION_DAYS = tostring(var.backup_retention_days)
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.lambda_basic_logs,
    aws_iam_role_policy.backup_lambda_policy
  ]
}