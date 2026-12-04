variable "name_prefix" { type = string }
variable "account_id" { type = string }
variable "region" { type = string }
variable "api_name" { type = string }
variable "worker_name" { type = string }
variable "order_queue_arn" { type = string }
variable "order_dlq_arn" { type = string }
variable "orders_table_arn" { type = string }
variable "reports_bucket_arn" { type = string }
variable "allow_table_write" { type = bool }

locals {
  log_group_prefix = "arn:aws:logs:${var.region}:${var.account_id}:log-group:/aws/lambda"
  function_prefix  = "arn:aws:lambda:${var.region}:${var.account_id}:function"
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# order-api: may write its logs and send to the order queue. Nothing else.

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${local.log_group_prefix}/${var.api_name}:*"]
  }

  statement {
    sid       = "EnqueueOrders"
    actions   = ["sqs:SendMessage"]
    resources = [var.order_queue_arn]
  }
}

resource "aws_iam_role" "api" {
  name               = "${var.api_name}-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "api" {
  name   = "order-api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

# order-worker: consumes the order queue, writes one item per order and one report.
# The table write is a separate statement so that the lab can deploy the role without
# it and observe a real access-denied error.

data "aws_iam_policy_document" "worker" {
  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${local.log_group_prefix}/${var.worker_name}:*"]
  }

  statement {
    sid       = "ConsumeOrders"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [var.order_queue_arn]
  }

  dynamic "statement" {
    for_each = var.allow_table_write ? [1] : []

    content {
      sid       = "CompleteOrders"
      actions   = ["dynamodb:PutItem"]
      resources = [var.orders_table_arn]
    }
  }

  statement {
    sid       = "WriteReports"
    actions   = ["s3:PutObject"]
    resources = ["${var.reports_bucket_arn}/reports/*"]
  }
}

resource "aws_iam_role" "worker" {
  name               = "${var.worker_name}-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "worker" {
  name   = "order-worker"
  role   = aws_iam_role.worker.id
  policy = data.aws_iam_policy_document.worker.json
}

# Telemetry: what the replay exporter assumes. Read-only, and limited to the lab's own
# resources wherever IAM supports a resource. CloudWatch GetMetricData does not, so it is
# "*": the compensation is a dedicated account and the allowlist in the exporter.

data "aws_iam_policy_document" "telemetry_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
    }
  }
}

data "aws_iam_policy_document" "telemetry" {
  statement {
    sid       = "ReadMetrics"
    actions   = ["cloudwatch:GetMetricData"]
    resources = ["*"]
  }

  statement {
    sid     = "ReadLabLogs"
    actions = ["logs:FilterLogEvents"]
    resources = [
      "${local.log_group_prefix}/${var.api_name}:*",
      "${local.log_group_prefix}/${var.worker_name}:*",
    ]
  }

  statement {
    sid     = "ReadFunctionSettings"
    actions = ["lambda:GetFunctionConfiguration"]
    resources = [
      "${local.function_prefix}:${var.api_name}",
      "${local.function_prefix}:${var.worker_name}",
    ]
  }

  statement {
    sid       = "ReadQueueSettings"
    actions   = ["sqs:GetQueueAttributes"]
    resources = [var.order_queue_arn, var.order_dlq_arn]
  }
}

resource "aws_iam_role" "telemetry" {
  name                 = "${var.name_prefix}-telemetry"
  assume_role_policy   = data.aws_iam_policy_document.telemetry_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "telemetry" {
  name   = "read-lab-telemetry"
  role   = aws_iam_role.telemetry.id
  policy = data.aws_iam_policy_document.telemetry.json
}

output "api_role_arn" { value = aws_iam_role.api.arn }
output "worker_role_arn" { value = aws_iam_role.worker.arn }
output "telemetry_role_arn" { value = aws_iam_role.telemetry.arn }
