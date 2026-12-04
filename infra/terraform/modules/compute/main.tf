variable "api_name" { type = string }
variable "worker_name" { type = string }
variable "api_role_arn" { type = string }
variable "worker_role_arn" { type = string }
variable "order_queue_arn" { type = string }
variable "order_queue_url" { type = string }
variable "orders_table_name" { type = string }
variable "reports_bucket_name" { type = string }
variable "worker_version" { type = string }
variable "worker_timeout_s" { type = number }
variable "work_seconds" { type = number }
variable "worker_max_concurrency" { type = number }
variable "source_root" { type = string }

data "archive_file" "api" {
  type        = "zip"
  source_file = "${var.source_root}/order_api/handler.py"
  output_path = "${path.module}/.build/order_api.zip"
}

data "archive_file" "worker" {
  type        = "zip"
  source_file = "${var.source_root}/order_worker/handler.py"
  output_path = "${path.module}/.build/order_worker.zip"
}

# Log groups are created here, with a short retention, so that destroying the lab removes
# them. A group that Lambda creates on first use would outlive the lab and never expire.

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.api_name}"
  retention_in_days = 3
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/${var.worker_name}"
  retention_in_days = 3
}

resource "aws_lambda_function" "api" {
  function_name    = var.api_name
  role             = var.api_role_arn
  runtime          = "python3.13"
  handler          = "handler.handler"
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  timeout          = 5
  memory_size      = 128

  environment {
    variables = {
      ORDER_QUEUE_URL = var.order_queue_url
    }
  }

  depends_on = [aws_cloudwatch_log_group.api]
}

resource "aws_lambda_function" "worker" {
  function_name    = var.worker_name
  role             = var.worker_role_arn
  runtime          = "python3.13"
  handler          = "handler.handler"
  filename         = data.archive_file.worker.output_path
  source_code_hash = data.archive_file.worker.output_base64sha256
  timeout          = var.worker_timeout_s
  memory_size      = 128

  environment {
    variables = {
      ORDERS_TABLE   = var.orders_table_name
      REPORTS_BUCKET = var.reports_bucket_name
      WORKER_VERSION = var.worker_version
      WORK_SECONDS   = tostring(var.work_seconds)
    }
  }

  depends_on = [aws_cloudwatch_log_group.worker]
}

resource "aws_lambda_event_source_mapping" "orders" {
  event_source_arn = var.order_queue_arn
  function_name    = aws_lambda_function.worker.arn
  batch_size       = 1 # one order per invocation, as the documents describe

  scaling_config {
    maximum_concurrency = var.worker_max_concurrency
  }
}

output "api_function_name" { value = aws_lambda_function.api.function_name }
output "worker_function_name" { value = aws_lambda_function.worker.function_name }
output "api_log_group" { value = aws_cloudwatch_log_group.api.name }
output "worker_log_group" { value = aws_cloudwatch_log_group.worker.name }
