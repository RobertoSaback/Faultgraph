variable "name_prefix" { type = string }
variable "visibility_timeout_s" { type = number }
variable "max_receive_count" { type = number }

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name_prefix}-order-dlq"
  message_retention_seconds = 345600 # 4 days: longer than the source queue, so nothing expires unseen
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "orders" {
  name                       = "${var.name_prefix}-order-queue"
  visibility_timeout_seconds = var.visibility_timeout_s
  message_retention_seconds  = 86400
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.orders.arn]
  })
}

output "order_queue_arn" { value = aws_sqs_queue.orders.arn }
output "order_queue_url" { value = aws_sqs_queue.orders.url }
output "order_queue_name" { value = aws_sqs_queue.orders.name }
output "order_dlq_arn" { value = aws_sqs_queue.dlq.arn }
output "order_dlq_name" { value = aws_sqs_queue.dlq.name }
