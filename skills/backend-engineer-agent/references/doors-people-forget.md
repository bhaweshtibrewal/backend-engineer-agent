# Doors people forget

What the five words of `scripts/route_audit.py` mean, how to close each and where the script is blind. Sources read on
31 December 2026.

## WHO: is somebody asked who they are?

| What you see | Why it is a hole | Close it |
|---|---|---|
| A `"use server"` function with no check | It is a door like any route: the page around it protects nothing. [Next.js](https://nextjs.org/docs/app/api-reference/directives/use-server): "Always authenticate and authorize users before performing sensitive server-side operations" | Ask and test inside the function |
| Only `middleware.ts` (now `proxy.ts`) checks | Next.js calls it a place for [optimistic checks](https://nextjs.org/docs/app/guides/authentication). In March 2025 a request header let callers [skip it altogether](https://vercel.com/blog/postmortem-on-next-js-middleware-bypass), fixed in 14.2.25 and 15.2.3 | Keep it, and check in each door too |
| `const session = await auth()` and no `if` | The code asks and does not listen. Without a session it goes on, or crashes with a 500 | `if (!session) return 401` in the next line |
| `supabase.auth.getSession()` on a server | It reads the cookie "without revalidating it". [Supabase](https://supabase.com/docs/guides/auth/server-side/creating-a-client): "Never trust" it in server code | `getClaims()` or `getUser()` |
| A webhook or a cron address with no signature | Whoever knows the address can say "paid" | The provider's own verify function on the raw body, or a secret compared in constant time |
| The check comes after a write | The stranger gets a 401 and the row is already there | Move the check to the first line |

## WHOSE: does this row belong to them?

Signed in is not enough. `where: { id }` gives any signed-in person any row. Put the owner into the same query:
`where: { id, userId: user.id }`. Zero rows is a 404. A check in a second query leaves a gap between the two.

With row level security and a client that carries the user's own token, the database does this for you. With a service key it
does not: that key passes by every rule. So for each WHOSE line, look which client the door uses.

## BODY, LIMIT and WAIT

| Word | What goes wrong | Close it |
|---|---|---|
| BODY | The caller adds `"role": "admin"` or `"userId": 7` to the JSON and it lands in the row | Name each field you write |
| LIMIT | Fine with 40 rows, a timeout with 40,000. One customer can stop everybody | `take: 50` and a cursor (`references/route-patterns.md`) |
| WAIT | `fetch` waits as long as the other side likes and holds your function open. Python's `requests` has [no timeout by itself](https://requests.readthedocs.io/en/latest/user/quickstart/#timeouts), `httpx` stops after [5 seconds](https://www.python-httpx.org/advanced/timeouts/) | `fetch(url, { signal: AbortSignal.timeout(10_000) })`, `timeout=10` |

## Where the script is blind

- It sees that a check exists, not that it is the right one.
- A door made at run time, an imported handler, Django, Rails, Laravel, Go and tRPC are not read. It names the files it skipped.
- An owner in a variable with an odd name counts as "nothing ties it". An odd check name counts as "no check seen".
- "Open to anybody" may be right: a health check, a price list, a sign-up. Say so in a comment and move on.
