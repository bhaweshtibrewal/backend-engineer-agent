# Worked example: "accept clicked twice creates two records"

Everything here is invented. Company A runs a small invite tool. A user reports two memberships after two people
clicked accept on the same invite at once.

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
