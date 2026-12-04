variable "name_prefix" { type = string }
variable "limit_usd" { type = number }

variable "email" {
  type      = string
  sensitive = true
}

# Alerts only. A budget does not stop spending, and its data can lag by hours.
resource "aws_budgets_budget" "lab" {
  name         = "${var.name_prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = [20, 60, 100]

    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.email]
    }
  }
}
