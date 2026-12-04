# FaultGraph

FaultGraph is a platform that observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

## Language

### Systems

**FaultGraph**:
The observing platform: dashboard, investigator and retrieval laboratory.
_Avoid_: the app, the copilot

**Cloud Sandbox**:
The fictional order-processing backend that FaultGraph observes. It produces orders, queue activity, failures and telemetry.
_Avoid_: the store, the e-commerce, the lab (when meaning the monitored system)

### Scenarios

**Preset**:
A versioned, ready-made scenario configuration from the catalogue, such as Lambda Timeout.
_Avoid_: scenario (when meaning the catalogue entry), template

**Scenario Run**:
One isolated execution of a Preset, of a custom configuration or of a Replay, owned by a single session.
_Avoid_: scenario, simulation, incident

**Replay**:
A frozen, sanitised recording of telemetry that a Scenario Run can reproduce under the Virtual Clock. It has no Answer Key.
_Avoid_: recording (in code), snapshot, real run

**Lab**:
The real AWS copy of the Cloud Sandbox, deployed once by an operator to capture a Replay and then destroyed.
_Avoid_: production, the AWS environment, sandbox

**Incident**:
What the investigator observes and records from telemetry. It is never the configuration that was injected.
_Avoid_: scenario, fault, preset

**Answer Key**:
The private cause injected into a Scenario Run. The investigator never sees it.
_Avoid_: ground truth, gold label, gabarito

**Virtual Clock**:
The position in time of a Scenario Run, which decides what is observable. It moves faster than real time and can be paused.
_Avoid_: timer, playback, simulation time

**Session**:
The anonymous visitor identity that owns Scenario Runs and Investigations.
_Avoid_: user, account, login

### Corpus

**Source**:
One allowlisted document of the corpus, with a recorded rights review.
_Avoid_: file, page, doc

**Runbook**:
A Source written for this project that describes how to recognise and handle one kind of failure.
_Avoid_: playbook, guide

**Section**:
The content under one heading of a Source. It is the unit that Relevance Judgments point at.
_Avoid_: chunk, passage

**Chunk**:
A retrievable excerpt of one Section, produced by one version of the chunker.
_Avoid_: section, passage, document

**Index Bundle**:
An immutable, checksummed set of files holding every Chunk of one corpus version.
_Avoid_: index, snapshot, database

### Investigation

**Investigation**:
One user question processed by the agent, from submission to a terminal state.
_Avoid_: run, query, chat

**Observation**:
A piece of telemetry visible in a Scenario Run: a metric point, a log record or an event.
_Avoid_: evidence, signal, data point

**Signal**:
A fact that code computes from Observations, together with the Evidence it rests on.
_Avoid_: finding, metric, insight

**Evidence**:
An item attached to an Investigation under its own identifier. It is either an Observation or a document excerpt.
_Avoid_: source, context, observation

**Citation**:
The link from a claim in an answer to a piece of Evidence.
_Avoid_: reference, source, footnote

**Finding**:
A claim stating a fact about the environment that Evidence supports.
_Avoid_: observation, conclusion, root cause

**Hypothesis**:
A claim offering a possible explanation that Evidence does not yet confirm.
_Avoid_: finding, cause

**Recommendation**:
A claim proposing an action for a human to take.
_Avoid_: remediation, fix

**Quality Gate**:
The rule-based decision on whether the Evidence supports the kind of answer that was asked for.
_Avoid_: confidence score, judge, guardrail

### Evaluation

**Evaluation Run**:
One execution of the offline benchmark under a fixed configuration.
_Avoid_: run, experiment, eval

**Relevance Judgments**:
The graded scores, from 0 to 3, stating which Sections are relevant to each benchmark query.
_Avoid_: ground truth, gold labels, answer key

**Pooled Judgment**:
A Relevance Judgment added after an Evaluation Run, for a Section that some configuration retrieved and the author of the set had not judged.
_Avoid_: extra label, post-hoc label

**Development Set**:
The queries or cases on which configurations and thresholds are chosen.
_Avoid_: training set, test set

**Holdout Set**:
The queries or cases written independently of the system and measured only after its configuration is frozen.
_Avoid_: test set, validation set

### Provenance

**Profile**:
Where and how FaultGraph is deployed: `local`, `public-demo`, `aws-demo` or `cloud`.
_Avoid_: mode, environment

**Data Mode**:
The origin of an observation: `simulated`, `replay` or `real`. It is independent of the Profile.
_Avoid_: profile, source, live
