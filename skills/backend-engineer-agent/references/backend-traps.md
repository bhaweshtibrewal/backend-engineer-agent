# Backend traps and how to close them

## Env and secret registry

- One list names every environment variable the code reads. A test scans the source for reads and fails on any
  name missing from the list. Where a container or worker has its own pass-through list, the test checks it too.
- The list holds names only. Values live in the platform's secret store.

## Money paths

- One server-side table holds every price. Nothing else (front end, config, copy) may hold a price.
- Meter only after the record and the insert both succeed.
- Take balance reservations under a transaction-scoped lock.
- Required tests: a cancel timed so it yields free use; a shared daily cap used up by free users; a refund that takes
  back more than a top-up gave.
- One fix round, then an independent review, before anyone is asked to approve going live.

## Error mapping

- A database that errors after a cold start is an infrastructure error, not an auth error. Never answer it with
  "signed out" or a login redirect.
- Review idle-timeout and connection defaults (key `timeouts`) when the platform scales to zero.

## Route collisions

- A new literal route under an existing parameter route never reaches its handler (`/files/:id` swallows
  `/files/list`). Use a fresh prefix or register literals first, and add a test that calls each new path.

## Runtimes and scripts

- Runtimes that strip types reject constructor parameter properties. Declare the field and assign it in the body.
- Probe and one-off scripts call exit after closing their clients, or they hang.

## Releases

- Publish packages and images from the pinned release commit or tag (key `release_ref`), never from the tip of main.
