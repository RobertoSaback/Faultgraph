# Read by the operator's tools (`terraform output -json > var/lab-outputs.json`).
# None of these is a secret, but they identify the account: the file is never committed.

output "account_id" {
  value = var.account_id
}

output "region" {
  value = var.region
}

output "worker_version" {
  value = var.worker_version
}

output "api_function" {
  value = module.compute.api_function_name
}

output "worker_function" {
  value = module.compute.worker_function_name
}

output "api_log_group" {
  value = module.compute.api_log_group
}

output "worker_log_group" {
  value = module.compute.worker_log_group
}

output "order_queue_name" {
  value = module.queues.order_queue_name
}

output "order_queue_url" {
  value = module.queues.order_queue_url
}

output "order_dlq_name" {
  value = module.queues.order_dlq_name
}

output "orders_table" {
  value = module.storage.orders_table_name
}

output "reports_bucket" {
  value = module.storage.reports_bucket_name
}

output "telemetry_role_arn" {
  value = module.iam.telemetry_role_arn
}
