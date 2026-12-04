variable "account_id" {
  description = "The dedicated lab account. Terraform refuses to run against any other."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be a 12-digit AWS account id."
  }
}

variable "region" {
  description = "Region of every resource of the lab. A new AWS account may be restricted to one region; use that one."
  type        = string
  default     = "us-east-2"
}

variable "owner" {
  description = "Who answers for these resources. Used as a tag; do not put an e-mail address here."
  type        = string
}

variable "expires_on" {
  description = "Date (YYYY-MM-DD) by which the lab must be destroyed. Used as a tag."
  type        = string
}

variable "name_prefix" {
  description = "Prefix of every resource name."
  type        = string
  default     = "faultgraph-lab"
}

# Settings of the worker. Changing them is how a controlled failure is produced.

variable "worker_version" {
  description = "Label of this deployment of the worker. It appears in every log line."
  type        = string
  default     = "v1"
}

variable "worker_timeout_s" {
  description = "Function timeout of the worker."
  type        = number
  default     = 10

  validation {
    condition     = var.worker_timeout_s >= 1 && var.worker_timeout_s <= 60
    error_message = "worker_timeout_s must be between 1 and 60."
  }
}

variable "work_seconds" {
  description = "How long the worker spends on one order. Above worker_timeout_s, every invocation times out."
  type        = number
  default     = 0.2

  validation {
    condition     = var.work_seconds >= 0 && var.work_seconds <= 90
    error_message = "work_seconds must be between 0 and 90."
  }
}

variable "allow_table_write" {
  description = "When false, the worker's role lacks dynamodb:PutItem and every write is denied."
  type        = bool
  default     = true
}

variable "visibility_timeout_s" {
  description = "Visibility timeout of the order queue. AWS recommends six times the function timeout."
  type        = number
  default     = 60

  validation {
    condition     = var.visibility_timeout_s >= 1 && var.visibility_timeout_s <= 600
    error_message = "visibility_timeout_s must be between 1 and 600."
  }
}

variable "max_receive_count" {
  description = "Receives after which a message moves to the dead-letter queue."
  type        = number
  default     = 3
}

variable "worker_max_concurrency" {
  description = "Most concurrent invocations the queue may start. The minimum AWS accepts is 2."
  type        = number
  default     = 2
}

variable "budget_email" {
  description = "Address for budget alerts. Empty creates no budget. An alert is not a spending cap."
  type        = string
  default     = ""
  sensitive   = true
}

variable "budget_limit_usd" {
  description = "Monthly amount the budget alerts are measured against."
  type        = number
  default     = 5
}
