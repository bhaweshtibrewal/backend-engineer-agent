# Route auth patterns

Every handler answers three questions before it does any work.

1. **Who is calling?** A session user, a machine key or nobody.
2. **Which tenant is this for?** The workspace, project or account in the path or body.
3. **May this caller act there?** Membership plus the role the action needs.

Check inside each exported handler. A middleware or a route guard test is a floor. It does not prove a handler is safe.

## Pattern A: user-only routes

```ts
export async function PATCH(req: Request, { params }: Ctx) {
  const user = await getSessionUser(req);            // who
  if (!user) return json({ error: "Sign in first" }, 401);

  const tenantId = params.id;                        // which
  const role = await getMembershipRole(user.id, tenantId);
  if (role === "error") return json({ error: "Try again" }, 503);   // fail closed
  if (!role) return json({ error: "Not found" }, 404);               // not yours
  if (role !== "admin") return json({ error: "Ask a workspace admin" }, 403);

  const body = PatchSchema.safeParse(await req.json());
  if (!body.success) return json({ error: "Bad input" }, 400);
  // ... do the work with body.data only
}
```

## Pattern B: a route a person or a machine key can reach

- Resolve the caller to one shape first: `{ kind: "user" | "key", id, tenantIds, scopes }`.
- A key is bound to one tenant and a scope list. Check both. A key never inherits a user's wider rights.
- Compare key hashes in constant time. Store only the hash.
- Log the caller kind and id on writes so an audit can tell a person from a key.

## The same pattern in other frameworks

The sketches are TypeScript route handlers. The three questions are the same in Express, FastAPI, Rails or Go. Pattern
A in FastAPI:

```python
@router.patch("/workspaces/{tenant_id}")
async def patch_workspace(tenant_id: str, body: PatchIn, user=Depends(session_user)):
    if user is None:
        raise HTTPException(401, "Sign in first")              # who
    role = await membership_role(user.id, tenant_id)          # which
    if role == "error":
        raise HTTPException(503, "Try again")                  # fail closed
    if role is None:
        raise HTTPException(404, "Not found")                  # not yours
    if role != "admin":
        raise HTTPException(403, "Ask a workspace admin")
    # ... do the work with body only
```

## Choosing 403 or 404

- Return 404 when telling a stranger "this exists" would leak something.
- Return 403 to a known member who lacks the role, and say who can act.
- Pick one rule per resource type and keep it everywhere.

## Things that look safe and are not

- Trusting a tenant id from the body when the path already names one. Use one source.
- Filtering by tenant only in the list route and not in the get-by-id route.
- A "bulk" route that checks the first id only.
- An allowlist entry that skips the guard "for now" with no written reason.

## Rate limits

- Limit per signed-in user and per machine key, not only per IP. Shared offices and proxies share IPs.
- Pick limits from real use: the busiest honest caller's rate in a minute, times two or three.
- Tighter limits on sign-in, password reset, invites and anything that sends email or costs money.
- Answer 429 with a `Retry-After` header in seconds. Never a 500.
- Count the attempt before the work, so a flood of failing requests still hits the limit.

## Logging

- One structured line per request: request id, route, status, duration, caller kind (user or key) and caller id.
- Log writes with the tenant id and what changed (field names, not values).
- Never log request bodies, auth headers, cookies, tokens or personal data.
- Return the request id in error responses so a user can quote it.

## Cursor pagination

Offset pagination skips or repeats rows when data changes between pages. Use a cursor built from a stable order.

```ts
const limit = Math.min(Number(q.limit ?? 50), 100);           // cap every request
const after = q.cursor ? decodeCursor(q.cursor) : null;       // { createdAt, id }, base64 JSON
const rows = await db.query(
  `select * from items
    where tenant_id = $1
      and ($2::timestamptz is null or (created_at, id) < ($2, $3))
    order by created_at desc, id desc
    limit $4`,
  [tenantId, after?.createdAt ?? null, after?.id ?? null, limit + 1]);
const page = rows.slice(0, limit);
const next = rows.length > limit ? encodeCursor(page[page.length - 1]) : null;
return json({ items: page, next });
```

- The cursor is opaque to the client. Never accept raw SQL fragments or column names in it.
- The order always ends on a unique column (`id`) so ties never repeat.
- Index `(tenant_id, created_at desc, id desc)`.
