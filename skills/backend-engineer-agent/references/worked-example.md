# Worked example: a door list, then a double accept

Everything here is invented. First a founder's app with eight doors, then one bug at Company A.

## The door list

The app sends invoices. It has one founder and 60 customers. `scripts/sample-app` is its code, and this is the head of the real
output of `python3 scripts/route_audit.py scripts/sample-app`:

```text
8 doors in 5 files. WHO 3, WHOSE 2, BODY 1, LIMIT 1, WAIT 1
```

After opening each line:

| Door | What a stranger can do | Verdict |
|---|---|---|
| action `deleteProject()` | Delete any project by its id, with no account | Hole, fix first |
| `POST /api/webhooks/pay` | Mark any invoice as paid | Hole, fix first |
| `GET /api/invoices/[id]` | Any customer reads any other customer's invoice | Hole |
| `PATCH /api/invoices/[id]` | A customer changes the amount or the owner of an invoice | Hole |
| action `renameTeam()` | Nothing: without a session it crashes with a 500 | Bug, small |
| `GET /api/invoices` | Slow once a customer has thousands | Later |
| `POST /api/invoices` | Hangs when the rate service hangs | Later |

Eight doors, seven with something missing: four holes, one small bug, two for later. `GET /api/notes` is clean. The fix of the third hole is one
word in one query: `where: { id: params.id, userId: user.id }`.

## "Accept clicked twice creates two records"

Company A runs a small invite tool. A user reports two memberships after two people clicked accept on the same invite at
once.

## 1. Intake

- Goal: accepting an invite twice creates one membership.
- Done when: a racing double accept gives one membership row and the second caller gets a clear answer.
- Files: `app/api/invites/[id]/accept/route.ts`, `tests/invites-accept.test.ts`.

## 2. Read first

The handler checks the session and the invite, then inserts a membership and marks the invite accepted in two
separate steps (route.ts lines 18 to 31). Nothing ties the insert to the invite's state.

## 3. The failing test (written first)

```ts
test("two racing accepts create one membership", async () => {
  const invite = await fakeInvite({ status: "pending", tenant: "company-a" });
  const [a, b] = await Promise.all([accept(invite.id, userA), accept(invite.id, userB)]);
  expect([a.status, b.status].sort()).toEqual([200, 409]);
  expect(await countMemberships("company-a", [userA.id, userB.id])).toBe(1);
});
```

It failed on the old code: both calls returned 200 and the count was 2.

## 4. The fix

```ts
const claimed = await db.query(
  `update invites set status = 'accepted', accepted_by = $2
    where id = $1 and status = 'pending' returning tenant_id`, [inviteId, user.id]);
if (claimed.rowCount === 0) return json({ error: "This invite was already used" }, 409);
await db.query(
  `insert into memberships (tenant_id, user_id, role) values ($1, $2, 'member')
   on conflict (tenant_id, user_id) do nothing`, [claimed.rows[0].tenant_id, user.id]);
```

The state change is conditional on the prior state. The insert is idempotent by a unique key.

## 5. The hand-back block

```markdown
## Result: invite accept race

**Goal:** a double accept creates one membership.
**Status:** done

**What changed**
- app/api/invites/[id]/accept/route.ts: conditional claim of the invite, then an idempotent insert.

**Tests**
- New: "two racing accepts create one membership". The bug test failed before the fix: yes.
- Output: 41 passed, 0 failed. Type check clean. Build clean. Lint clean.

**Depends on**
- The unique index on memberships (tenant_id, user_id). Already applied.

**Needs independent review:** yes. Why: membership is tenancy.

**Open risks or follow-ups**
- The decline route has the same shape. Not changed here.

**Not done and why**
- Nothing.
```
