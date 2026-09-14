variable "validation_availability_zone" {
  description = "Availability Zone used for the temporary EC2 validation target"
  type        = string
  default     = "us-east-1a"
}

variable "enable_validation_target" {
  description = "Create a temporary EC2 instance for backup workflow validation"
  type        = bool
}

data "aws_ami" "amazon_linux_2023" {
  count       = var.enable_validation_target ? 1 : 0
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }

  filter {
    name   = "architecture"
    values = ["x86_64"]
  }

  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

data "aws_vpc" "default" {
  count   = var.enable_validation_target ? 1 : 0
  default = true
}

data "aws_subnets" "default" {
  count = var.enable_validation_target ? 1 : 0

  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default[0].id]
  }

  filter {
    name   = "availability-zone"
    values = [var.validation_availability_zone]
  }

  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

resource "aws_security_group" "validation_target" {
  count = var.enable_validation_target ? 1 : 0

  name        = "aws-backup-validation-target"
  description = "No-ingress security group for backup platform validation"
  vpc_id      = data.aws_vpc.default[0].id

  tags = {
    Name        = "aws-backup-validation-target"
    Environment = "validation"
    ManagedBy   = "terraform"
    Project     = "aws-backup-operations-platform"
  }
}

resource "aws_instance" "backup_validation_target" {
  count = var.enable_validation_target ? 1 : 0

  ami                         = data.aws_ami.amazon_linux_2023[0].id
  instance_type               = "t3.micro"
  subnet_id                   = sort(data.aws_subnets.default[0].ids)[0]
  vpc_security_group_ids      = [aws_security_group.validation_target[0].id]
  associate_public_ip_address = false

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 8
    encrypted             = true
    delete_on_termination = true
  }

  tags = {
    Name        = "backup-platform-validation"
    backup      = "true"
    Environment = "validation"
    ManagedBy   = "terraform"
    Project     = "aws-backup-operations-platform"
  }

  volume_tags = {
    Name        = "backup-platform-validation-root"
    Environment = "validation"
    ManagedBy   = "terraform"
    Project     = "aws-backup-operations-platform"
  }
}

output "validation_instance_id" {
  description = "Temporary EC2 validation instance ID"
  value       = var.enable_validation_target ? aws_instance.backup_validation_target[0].id : null
}

output "validation_volume_id" {
  description = "Root EBS volume attached to the validation instance"
  value       = var.enable_validation_target ? aws_instance.backup_validation_target[0].root_block_device[0].volume_id : null
}
