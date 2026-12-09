# The AWS lab

A small, real copy of the order backend. It exists to produce real telemetry once, be exported as a Replay, and be destroyed (D-15). FaultGraph never reads it while it runs: the investigator works on the exported Replay.

The lab was applied once, on 2026-12-04 in `us-east-2`, and exported as the Replay `lab-worker-timeout` (`data/replays`). What that session showed is at the end of this page.

## What it creates

| Resource | Notes |
|---|---|
| Lambda `order-api` | Validates an order and sends it to the queue. Invoked by the operator; no URL, no API Gateway. |
| Lambda `order-worker` | One message per invocation. Conditional write to the table, then a report in the bucket. |
| SQS `order-queue` and `order-dlq` | Standard queues with a redrive policy and SSE. |
| DynamoDB `orders` | On-demand. |
| S3 reports bucket | Private, encrypted, objects expire after 7 days, emptied on destroy. |
| Two CloudWatch log groups | 3 days of retention, removed on destroy. |
| Three IAM roles | One per function, plus a read-only `telemetry` role that the exporter assumes. |
| Budget (optional) | E-mail alerts at 20, 60 and 100 percent. An alert is not a spending cap. |

Every resource is tagged `Project=FaultGraph`, `Environment=lab`, `Owner` and `ExpiresOn`. Nothing is reachable from the internet.

## Cost

An estimate, not a measurement: a session sends a few hundred orders, which is a few hundred Lambda invocations and SQS requests, a few hundred DynamoDB writes, and a few megabytes of logs. At public prices that is cents, and most of it falls inside the free tier where the account has one. The agreed ceiling is US$5 (D-15). The lab holds nothing that bills while idle except stored logs and objects, both of which expire.

## Permissions

- `order-api` may write its own logs and send to the order queue.
- `order-worker` may write its own logs, consume the order queue, put items in the orders table and put objects under `reports/`.
- `telemetry` may call `cloudwatch:GetMetricData` (which IAM cannot scope to a resource), `logs:FilterLogEvents` on the two log groups, `lambda:GetFunctionConfiguration` on the two functions and `sqs:GetQueueAttributes` on the two queues.

The operator who applies the Terraform needs rights to create these resources. The investigator has no AWS credentials at all.

## Procedure

Terraform is not required on the machine: `infra/install-terraform.sh` downloads a pinned version into `.tools/` and verifies its checksum.

1. Use temporary credentials of the **dedicated lab account**. Do not put them in a file in this repository.
2. `cp infra/terraform/environments/lab/terraform.tfvars.example infra/terraform/environments/lab/terraform.tfvars` and fill it in. The provider refuses any account other than `account_id`.
3. `make aws-plan`. Read the plan. It must add only the resources above.
4. `make aws-apply CONFIRM=apply`, then `uv run --extra aws faultgraph lab whoami`.
5. Healthy period: `make aws-smoke COUNT=30`. Wait a few minutes.
6. Provoke one failure by changing the variables and repeating steps 3 and 4, then `make aws-smoke` again:
   - timeouts: `worker_version = "v2"`, `worker_timeout_s = 3`, `work_seconds = 5`, `visibility_timeout_s = 20`;
   - access denied: `worker_version = "v3"`, `allow_table_write = false`;
   - invalid payloads: `make aws-smoke COUNT=10 INVALID=10`.
7. Wait until the messages reach the dead-letter queue and at least three minutes more, then export:

   ```bash
   uv run --extra aws faultgraph lab export \
     --start 2026-12-05T14:00:00-03:00 --end 2026-12-05T14:30:00-03:00 \
     --replay-id lab-worker-timeout --title "..." --description "..." \
     --step "Sent 30 orders to a healthy worker" --step "Deployed v2 with a 3 s timeout"
   ```

8. Read `data/replays/<replay_id>/` before committing it. The export refuses to write account ids, ARNs, request ids, IP and e-mail addresses or access keys, and the loader refuses to read them, but a person reads it too.
9. `make aws-destroy CONFIRM=destroy`, then `make aws-leftovers`. It must list nothing; if it lists something, check that resource directly before concluding it exists.

State and plans stay on the operator's machine (`*.tfstate`, `*.tfplan`, `terraform.tfvars` and `var/` are ignored by git). The state is local because the lab lives for hours.

## What the first session showed

- **The region is not a free choice in a new account.** Accounts created through the current AWS sign-up are pinned to one region by the country of the contact address (`us-east-2` for the Americas), and a service control policy denies the rest. The first apply targeted `us-east-1` and was denied at the queues, the table and the bucket, after creating two log groups and three roles, which were destroyed. Check the project's region in AWS Settings before planning.
- **Credentials came from `aws login`**, which hands the terminal the console session's temporary credentials. boto3 needs `botocore[crt]` to read that profile; the session exported them to the environment instead (`aws configure export-credentials --format env`).
- **The Python 3.13 runtime does not write "Task timed out".** A stopped invocation appears only as its `REPORT` line with `Status: timeout`. The exporter reads both forms; the first export missed all 72 timeouts.
- **`order-api` timed out twice on its cold start** (5 s limit, 128 MB), so 28 of the first 30 orders were accepted. Those two timeouts are in the Replay.
- **The leak check rejected two metric values** whose decimal fraction had twelve digits in a row. Metric values are now rounded to three decimals.
- **The tag index lags after a destroy.** `make aws-leftovers` still listed the event source mapping minutes after it was gone; listing mappings, functions, queues, tables, buckets, log groups and roles directly returned none. A non-empty listing right after a destroy needs that second check.
- Timeline of the recording (UTC): orders to a healthy worker from 21:06 to 21:08; worker v2 deployed at 21:12; 24 orders from 21:12 to 21:15; all 24 in the dead-letter queue by 21:19.

## What the Replay does not hold

- Queue events. SQS publishes metrics, not a record per message. What the simulator shows as `message.received` from the queue appears here as a log line of the worker.
- Sub-minute detail in metrics. CloudWatch publishes these once a minute; queue gauges are each minute's maximum.
- Anything from before the last deployment of the worker except what is in the window: only the most recent deployment is recorded.
