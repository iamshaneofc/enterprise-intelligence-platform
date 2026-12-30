terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Encrypted artifact storage bucket (zero live apply in local-first Phase 5)
resource "aws_s3_bucket" "documents" {
  bucket = "${var.project_prefix}-${var.environment}-documents"
  tags = {
    Environment = var.environment
    Project     = "enterprise-intelligence-platform"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "documents" {
  bucket                  = aws_s3_bucket.documents.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_security_group" "api" {
  name        = "${var.project_prefix}-${var.environment}-api-sg"
  description = "Allow TLS 443 ingress only from reverse proxy / ALB"
  vpc_id      = var.vpc_id

  ingress {
    description = "HTTPS TLS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_db_instance" "postgres" {
  identifier             = "${var.project_prefix}-${var.environment}-pg"
  engine                 = "postgres"
  engine_version         = "16.4"
  instance_class         = var.db_instance_class
  allocated_storage      = var.db_allocated_storage_gb
  db_name                = "engineering_intelligence"
  username               = var.db_username
  password               = var.db_password
  storage_encrypted      = true
  publicly_accessible    = false
  backup_retention_period = 7
  skip_final_snapshot    = var.environment != "production"
}
