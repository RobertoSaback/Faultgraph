# Runbook: failures after a deployment

## Scope

Use this runbook when a component starts failing shortly after a new version was deployed.

## Architecture assumptions

Each deployment of a Sandbox component is recorded as a `deployment.recorded` event with the component, the version and the time. Log lines carry the version that produced them.

## Symptoms

- `Errors` rises within minutes of a `deployment.recorded` event.
- The failing log lines carry the new version.

## Correlation is not causation

A failure that begins after a deployment is associated with it in time. That is a reason to suspect the deployment. It is not proof. Traffic changes, dependency failures and expired credentials also begin at arbitrary moments, and some of those moments fall after a deployment.

## Evidence required

Three levels of evidence exist, and the conclusion must match the level reached.

| Evidence | What may be stated |
|---|---|
| Errors began after the deployment | The deployment is a suspect |
| Errors come only from the new version, while the old version handled the same kind of request without them | The new version is strongly implicated |
| The error names something the deployment changed, or the failure is reproduced on the new version and absent on the old one | The deployment caused the failure |

Without the deployment record itself, none of these can be stated. A regression cannot be confirmed for a window in which no deployment is on record.

## Alternative explanations

- **A coincident change in load.** Check whether arrivals changed at the same time.
- **A dependency failure.** Errors that carry `DOWNSTREAM_UNAVAILABLE` point away from the deployed code.
- **A configuration change, not a code change.** A new timeout, memory setting or permission can arrive in the same deployment.
- **A slow first invocation.** Errors confined to the first seconds after the deployment and then gone are a start-up effect.

## Read-only diagnostic queries

- Deployments of the component for the window, with version and time.
- `Errors` and `Invocations` for the component, split at the deployment time.
- Logs filtered by version, comparing the error codes before and after.

## Human remediation

- **Roll back** to the previous version when the new one is implicated and the failure is costly. Rolling back is also a test: if the errors stop, the evidence becomes much stronger.
- **Fix forward** when the defect is understood and the fix is small.

Neither is performed automatically.

## Verification

Compare the error rate in equal windows before the deployment, after it and after the remediation. The rate after remediation should return to the rate before the deployment.
