# Building on free inference endpoints

Free model endpoints are useful for demos and small features. Their limits belong to someone else and change without
notice. Re-measure before you rely on any number.

## Limits

- **Find out who the limit counts.** Many free tiers meter per caller (per signed-out visitor, per address or per
  key). Route every user through one server key and the whole app shares one small allowance. Where the terms allow,
  call from the user's browser. Otherwise queue requests and cap them per user.
- **Measure, do not trust the docs.** Call the endpoint until it refuses. The refusal text usually states the limit.
  Write it down with the date.
- **Before listing a model,** run one real request through it from start to finish. Keep a "proven on" date per model and let any automatic choice
  use proven models only. Hosted demo endpoints go down; check before each release.
- **Read the model's licence.** Some licences exclude regions or cap revenue. Choose models whose licence fits every
  market you serve.

## Fallbacks

- An ordered list of endpoints, each with a timeout (default 30 seconds; change to fit).
- After repeated failures (default 3 in a row), skip that endpoint for a cool-down (default 5 minutes).
- When all fail, show a plain message and keep the user's input. Never switch to a paid endpoint without the owner's
  written yes.
- Some free endpoints refuse requests from a local development address. Use a development-only route for local work
  that returns not found when built for production.

## Treat every answer as hostile

- Fetch result files only from the host that sent the answer.
- Stop reading once a size limit is reached; do not download first and check after.
- Check a file's leading bytes match the type you expect.
- Re-encode images to a raster format before showing them. A vector image file is a document that can carry script.
- Never show a provider's raw error text to users.

## Header and policy traps

- In some web frameworks a nonce-based content security policy cannot be combined with pre-rendered static shells.
  Pick one, or use the framework's hash-based option.
- Sample middleware matchers can skip prefetch requests and not-found pages, so those responses ship without the header.
  Apply it to all requests, skipping only static asset paths.
- A transport security header with subdomains and preload commits the whole domain. A sub-app on a shared domain
  should send only the max-age part.
- Development servers often listen on every network interface. Bind them to the local loopback address.
- After each feature, re-read the privacy text. A line like "nothing leaves your device" stops being true the day a
  result is saved to storage.
