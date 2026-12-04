# The FaultGraph lab: a small order-processing backend that exists to produce real
# telemetry once, be exported as a Replay, and be destroyed.
#
# Nothing here is reachable from the internet: there is no API Gateway, no function URL
# and no public bucket. The operator invokes order-api with their own credentials.

locals {
  api_name    = "${var.name_prefix}-order-api"
  worker_name = "${var.name_prefix}-order-worker"
}

check "visibility_covers_the_function_timeout" {
  assert {
    condition     = var.visibility_timeout_s >= var.worker_timeout_s
    error_message = "visibility_timeout_s must not be shorter than worker_timeout_s; SQS rejects the event source mapping otherwise."
  }
}

module "queues" {
  source = "../../modules/queues"

  name_prefix          = var.name_prefix
  visibility_timeout_s = var.visibility_timeout_s
  max_receive_count    = var.max_receive_count
}

module "storage" {
  source = "../../modules/storage"

  name_prefix = var.name_prefix
}

module "iam" {
  source = "../../modules/iam"

  name_prefix        = var.name_prefix
  account_id         = var.account_id
  region             = var.region
  api_name           = local.api_name
  worker_name        = local.worker_name
  order_queue_arn    = module.queues.order_queue_arn
  order_dlq_arn      = module.queues.order_dlq_arn
  orders_table_arn   = module.storage.orders_table_arn
  reports_bucket_arn = module.storage.reports_bucket_arn
  allow_table_write  = var.allow_table_write
}

module "compute" {
  source = "../../modules/compute"

  api_name               = local.api_name
  worker_name            = local.worker_name
  api_role_arn           = module.iam.api_role_arn
  worker_role_arn        = module.iam.worker_role_arn
  order_queue_arn        = module.queues.order_queue_arn
  order_queue_url        = module.queues.order_queue_url
  orders_table_name      = module.storage.orders_table_name
  reports_bucket_name    = module.storage.reports_bucket_name
  worker_version         = var.worker_version
  worker_timeout_s       = var.worker_timeout_s
  work_seconds           = var.work_seconds
  worker_max_concurrency = var.worker_max_concurrency
  source_root            = "${path.module}/../../../lambda"
}

module "budget" {
  source = "../../modules/budget"
  count  = var.budget_email == "" ? 0 : 1

  name_prefix = var.name_prefix
  email       = var.budget_email
  limit_usd   = var.budget_limit_usd
}
