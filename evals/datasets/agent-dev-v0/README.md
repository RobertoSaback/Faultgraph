# agent-dev-v0

Ten fixed cases for the investigator. Each case names a question, optionally a Preset and
the virtual second at which the question is asked, and the terminal statuses that count
as acceptable.

This is a draft development set written by the author of the investigator. It checks
behaviour: the terminal status, whether the investigator declines when it should, whether
every Citation points at Evidence that exists, and whether a term it must not know shows
up. It does not judge whether an answer is correct.

`forbid` lists terms that must not appear in the summary, claims, limitations or evidence
of the answer.
