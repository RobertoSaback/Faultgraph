variable "name_prefix" { type = string }

resource "aws_dynamodb_table" "orders" {
  name         = "${var.name_prefix}-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }
}

resource "aws_s3_bucket" "reports" {
  bucket_prefix = "${var.name_prefix}-reports-"

  # The bucket holds only derived reports of synthetic orders. Destroying the lab must
  # not leave it behind because it is not empty.
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "reports" {
  bucket = aws_s3_bucket.reports.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    id     = "expire-reports"
    status = "Enabled"

    filter {}

    expiration {
      days = 7
    }
  }
}

output "orders_table_arn" { value = aws_dynamodb_table.orders.arn }
output "orders_table_name" { value = aws_dynamodb_table.orders.name }
output "reports_bucket_arn" { value = aws_s3_bucket.reports.arn }
output "reports_bucket_name" { value = aws_s3_bucket.reports.bucket }
