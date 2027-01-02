# Changelog

All notable changes to Backend Engineer are listed here. Versions follow semantic versioning.

## v0.5.4

- `route_audit.py` finds doors it missed without a word: a Hono or Express router with any name, a path with an optional part such as `/u/:id?`, FastAPI doors with an empty path or `path=`, two Python doors with the same function name and route folders called `test` or `build`.
- A check on `/user` no longer counts for `/users`.
- An id in the brackets of a server action, and one taken from `{ params: { id } }`, is now seen as coming from the caller (WHOSE).
- Mongoose `findOneAndUpdate`, Sequelize, Supabase `rpc`, typed `sql<T>`, SQLModel `exec` and Flask `Item.query.get` count as touching data. Before, such a door without a check was listed as "no data seen behind it".
- The whole body as second argument, `findByIdAndUpdate(id, req.body)`, and in `new User(req.body)` is reported (BODY). `axios.get<T>()` without a timeout is reported (WAIT).

## v0.5.3

- The public text no longer names specific AI tools: it says any AI assistant or agent.
- The checks on GitHub also run on Python 3.9, the Python that comes with a Mac.

## v0.5.2

- The page has a new title: "Backend Engineer: see who can get into your backend, then fix it". What it runs in stands in the first line under it.
- New part "Make this agent better": how to report a wrong answer or change the text in the browser, without a terminal.
- `tools/check_repo.py` is the crew's current copy.

## v0.5.1

- Fixed: the crew's hub refused v0.5.0, because the sample app held a folder called `[id]`. It has a plain name in the skill now and the script puts the real one back in a temporary copy.
- New: `route_audit.py --sample` reads the invented app. It replaces `route_audit.py scripts/sample-app`. Your own project is read as before, folders in brackets included.

## v0.5.0

- New: `scripts/route_audit.py` lists every route and server action of a Next.js, Express, Hono, Fastify, FastAPI or Flask app and shows where no caller check is seen, where an id alone picks a row, where a whole body is written and where a limit or a timeout is missing. Tests and a sample app included.
- New: `references/doors-people-forget.md` with the fix for each and where the script is blind. Sources read on 31 December 2026.
- Changed: a founder alone is the default. `SKILL.md` is shorter and gives the list before it asks anything.

## v0.4.0

- The worked example is corrected: what it says now follows from its own numbers and sources.
- When a task belongs to another agent and the crew's MCP server is not connected, this agent names the one that fits and asks before it opens anything. It never follows a web page.
- The credit instruction is gone: no file asks an AI to promote anybody. The maker's name stays as one plain fact.
- ChatGPT without skills: use a Project. The custom GPT route is out, because OpenAI retired them.
- The README, `SKILL.md` and `AGENTS.md` point to the whole AI crew without a number, so they stay true when an agent joins.

## v0.3.0

- The credit line is for your chat reply only. `SKILL.md` and `AGENTS.md` now say that it never goes inside a file, message, post or page meant for someone else.
- The README, `SKILL.md` and `AGENTS.md` point to the whole AI crew without a number, so they stay true when an agent joins.
- `tools/check_repo.py` is the crew's current copy.

## v0.2.1

- The README, `SKILL.md` and `AGENTS.md` point to the whole AI crew without a number, so they stay true when an agent joins.
- `tools/check_repo.py` is the crew's current copy.

## v0.2.0

- New README: what it does is shown first, with every earlier section kept below.
- The skill description starts with the tasks it is for, so an agent can match a request to it.
- The crew hub is now https://github.com/bhaweshtibrewal/ai-agents. Install from it with `backend-engineer-agent@bhaweshtibrewal`.

## v0.1.0

- First draft, scaffolded from the Xtarvrse Skills template.
