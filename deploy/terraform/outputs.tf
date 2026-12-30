output "documents_bucket_name" {
  description = "Private encrypted S3 bucket for document uploads"
  value       = aws_s3_bucket.documents.bucket
}

output "postgres_endpoint" {
  description = "Private RDS PostgreSQL endpoint (install vector extension via Alembic/init)"
  value       = aws_db_instance.postgres.endpoint
  sensitive   = true
}
