# Every cloud resource is opt-in and capped

No code path creates or enables a paid resource by default. AWS, Bedrock, schedules and the public VM are each switched on explicitly, and `terraform apply` and `destroy` always wait for a human. The application reserves an estimated cost before each paid call and refuses when a quota is exhausted.

## Consequences

Application quotas limit what the application spends. They are not a cap on the AWS account, and budget alerts are warnings, not limits.
