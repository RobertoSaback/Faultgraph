# Plain sqlite3 with SQL migrations, no ORM

Persistence uses the standard-library `sqlite3` module and versioned SQL migration files. The job queue depends on `BEGIN IMMEDIATE`, leases with fencing tokens and short, explicit transactions, which are easier to write and review as direct SQL than through an ORM session.

## Consequences

There is no model layer to generate queries, so every query is written by hand. Moving to PostgreSQL later means rewriting SQL dialect details, not just changing a connection string.
