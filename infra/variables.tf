variable "aws_region" {
  description = "AWS region for deployment"
  type        = string
  default     = "us-east-1"
}

variable "lambda_function_name" {
  description = "Name of the backup Lambda function"
  type        = string
  default     = "aws-data-backup-pipeline"
}

variable "backup_bucket" {
  description = "Centralized S3 backup bucket name"
  type        = string

  validation {
    condition     = length(var.backup_bucket) >= 3 && length(var.backup_bucket) <= 63
    error_message = "backup_bucket must be between 3 and 63 characters."
  }
}

variable "alert_email" {
  description = "Email address for backup alert notifications"
  type        = string
}

variable "backup_retention_days" {
  description = "Retention period for backups"
  type        = number
  default     = 30

  validation {
    condition     = var.backup_retention_days > 0
    error_message = "backup_retention_days must be greater than 0."
  }
}

variable "enable_retention_cleanup" {
  description = "Opt in to scheduled deletion of expired project-owned EBS snapshots"
  type        = bool
  default     = false
}
