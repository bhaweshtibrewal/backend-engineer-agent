# Test checklist for a route change

Write these as fast unit tests against a fake data client where you can. Use a real database only where behaviour
depends on it (policies, constraints, transactions).

## Always

- [ ] Happy path: the right caller gets the right result and shape.
- [ ] No identity: 401.
- [ ] Member of another tenant: 404 or 403, per your rule. No data in the body.
- [ ] Member without the role: 403 with a "who can act" message.
- [ ] Bad input: 400. Unknown fields are ignored or refused, never written.
- [ ] Permission lookup throws: 503, never success.

## When the route writes

- [ ] The same request twice gives one effect (idempotency).
- [ ] Two racing requests: one wins, the other gets 409 or a no-op.
- [ ] Only intended columns change.

## When the route lists

- [ ] The limit is enforced, including a too-large requested limit.
- [ ] The cursor returns the next page with no gaps or repeats.
- [ ] Results contain only the caller's tenant.

## When fixing a bug

- [ ] The new test fails on the old code. Say so in the hand-back.
- [ ] The test name says the bug in plain words.

## Fixtures

- Use neutral names such as Company A and Company B, user-a and user-b.
- No real emails, keys or tokens. Use obvious fakes like `test-key-not-real`.
