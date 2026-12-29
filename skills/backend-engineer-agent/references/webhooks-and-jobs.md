# Receiving webhooks and handing off slow work

Webhook receivers are a daily backend job and the commonest source of double charges.

## The receiver, in order

1. **Read the raw body** before any JSON parsing. Signatures are computed over the exact bytes.
2. **Verify the signature** with the provider's shared secret, using a constant-time compare. Include the timestamp
   header in the signed string when the provider supports it.
3. **Reject replays.** Refuse a timestamp older than five minutes. Keep a table of seen event ids.
4. **Dedupe by event id.** Insert the event id with a unique constraint first. If the insert conflicts, answer 200 and
   stop: the event was already handled.
5. **Answer 2xx fast.** Store the event and enqueue the work. Do the slow part in a job. Providers retry on timeouts,
   which causes duplicates.
6. **Make the effect idempotent too.** The job checks state before acting (`where status = 'unpaid'`), so a retry is a
   no-op.

```ts
export async function POST(req: Request) {
  const raw = await req.text();
  if (!verifySignature(raw, req.headers, secret)) return json({ error: "Bad signature" }, 400);
  const event = JSON.parse(raw);
  if (isTooOld(event.timestamp)) return json({ error: "Stale" }, 400);
  const fresh = await insertEventIdOnce(event.id);    // unique constraint
  if (!fresh) return json({ ok: true }, 200);          // already handled
  await enqueue("handle-event", { id: event.id });
  return json({ ok: true }, 200);
}
```

## Handing slow work to a job

- Anything over a second, anything that calls a third party or anything that can be retried goes to a job.
- The route stores a row with status `queued` and returns 202 with the row id.
- The job, its retries and its schedule belong to Agent Runtime Engineer Agent (`agent-runtime-engineer-agent`). The route only enqueues.

## Tests

- [ ] A bad signature gets 400 and no row.
- [ ] The same event twice gives one effect.
- [ ] A stale timestamp gets 400.
- [ ] The route answers without waiting for the slow work.
