#!/usr/bin/env python3
"""List every door into your backend and what is missing at each one.

  python3 route_audit.py path/to/your/app
  python3 route_audit.py path/to/your/app --all      doors with nothing missing too
  python3 route_audit.py --sample                    the invented app next to this file, read from a temporary copy

Reads Next.js (route files, pages/api and "use server" actions), Express style routes (Express, Hono, Fastify) in JavaScript or
TypeScript and FastAPI or Flask in Python. For each door it looks for five things:
  WHO    who is calling. No check seen, one that is never tested or one that comes after the write
  WHOSE  an id from the caller goes into a query with nothing that ties the row to the caller
  BODY   the whole request body goes into a write
  LIMIT  a list read with no limit
  WAIT   a call to another service with no timeout

It reads text and follows helper functions by name inside the project. "Not seen" is a place to look, not a proven hole. It
cannot tell if a check is right, and it does not know your database rules (row level security). Nothing is run, changed or sent.
Standard library only. Exit codes: 0 no gap seen, 1 gaps, 2 nothing was read.
"""
from __future__ import annotations

import argparse
import ast
import pathlib
import re
import shutil
import sys
import tempfile

SKIP = {"node_modules", ".git", ".next", "dist", "build", "out", "coverage", ".venv", "venv", "__pycache__", "vendor", ".turbo",
        ".vercel", "test", "tests", "__tests__", "e2e", "site-packages"}
JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
VERBS = "GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS"
NEVER = {"create", "delete", "destroy", "new", "set", "update", "build", "start", "insert", "send", "list", "sign", "log", "clear",
         "refresh", "store", "make", "add", "remove", "render", "format", "use", "on", "redirect", "revoke", "generate"}
IDENT = {"getuser", "currentuser", "getcurrentuser", "requireuser", "ensureuser", "getsessionuser", "sessionuser", "getclaims",
         "getme", "withuser", "requiremember", "requirelogin", "loginrequired", "requiresignin", "issignedin", "isloggedin",
         "protect", "gettoken", "timingsafeequal", "safeequal", "safecompare", "constanttimeequal", "constructevent", "constructeventasync", "comparedigest", "getcurrentactiveuser"}
STRONG = {"auth", "authenticate", "authenticated", "authorize", "authorized", "authorise", "authed", "jwt", "clerk", "passport",
          "permission", "permissions", "admin", "role", "access"}
OWNER = (r"(?:user|member|owner|session|caller|account|tenant|org|organi[sz]ation|workspace|team|author|customer|profile|company)"
         r"(?:_?[iI][dD]\b|\??\.\w|s\b)|created_?[bB]y|auth\.uid|\b(?:owner|tenant|sub)\b|current_user|\bclaims\b")
DB = (r"\.(?:findMany|findFirst|findFirstOrThrow|findUnique|findUniqueOrThrow|findOne|findById|findByIdAndUpdate|findByIdAndDelete|find"
      r"|create|createMany|insertOne|insertMany|insert|update|updateOne|updateMany|upsert|delete|deleteOne|deleteMany|select|from|query"
      r"|execute|\$queryRaw\w*|\$executeRaw\w*|prepare|collection|filter|filter_by|get_or_404|scalars?|scalar_one\w*|add|merge|findOneAndUpdate|findOneAndDelete|findOneAndReplace|replaceOne|bulkWrite"
      r"|findAll|findAndCountAll|findByPk|findBy|findOneBy|bulkCreate|aggregate|rpc)\s*(?:<[^<>()]*>)?[(`]|\.destroy\(\s*\{|\bsql(?:<[^`;]*>)?`")
PY_DB = DB + r"|\.query\.\w+\(|\.exec\("
WRITE = (r"\.(?:create|createMany|insertOne|insertMany|insert|update|updateOne|updateMany|upsert|delete|deleteOne|deleteMany|findByIdAndUpdate"
         r"|findByIdAndDelete|\$executeRaw\w*|save|findOneAndUpdate|findOneAndDelete|findOneAndReplace|replaceOne|bulkWrite|bulkCreate)\s*[(`]|\.destroy\(\s*\{|\b(?:INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b")
FROM_CALLER = (r"\b(?:req|request|ctx\.req|ctx\.request|event)\.(?:params|query|body|nextUrl|path_params|query_params|args|form|json|get_json)\b"
               r"|\bc\.req\.(?:param|query|json|parseBody|valid)\b|\bsearchParams\b|\bparams\b|\bformData\b")
HOOK = re.compile(r"webhook|callback|/hooks?/|/cron|stripe-event", re.I)


def words(name):
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)]


def is_check(name):
    """Does this function name sound like it finds out or tests who is calling?"""
    last, w = name.split(".")[-1], words(name.split(".")[-1])
    if last.lower().replace("_", "") in IDENT or re.search(r"(?:^|\.)(?:jwt|passport)\.\w*(?:verify|authenticate)|\.auth\.getUser$", name):
        return True
    if not w or w[0] in NEVER or w[0] in ("sign", "forgot"):
        return False
    if set(w) & STRONG or (len(w) == 1 and w[0] in ("auth", "protected")):
        return not re.search(r"[Uu]rl|Error|Provider|Context|Client|Header$", last)
    if "session" in w and w[0] in ("get", "require", "validate", "verify", "check", "ensure", "assert", "read", "with", "server"):
        return True
    return bool({"token", "signature", "bearer", "secret", "hmac", "hash", "key", "user", "member", "owner", "login"} & set(w)
                and w[0] in ("verify", "validate", "check", "require", "ensure", "assert", "is", "can", "with"))


# A name that says "or else": the function itself stops the request.
STOPS = re.compile(r"^(?:require|ensure|assert|protect|verify|enforce|with|only|must|authenticate|login_?required|constructEvent)", re.I)
REFUSES = re.compile(r"\bthrow\b|\bredirect\(|\bunauthorized\(|\bforbidden\(|\bnotFound\(|\b40[134]\b|\bres(?:ponse)?\.(?:status|sendStatus)\(|\braise\b|\babort\(")


def mask(src):
    """(code without comments, the same with the text inside strings blanked). Lengths and lines stay the same."""
    keep, blank, i, n = list(src), list(src), 0, len(src)
    stack = []  # open template strings: brace depth inside ${ }

    def wipe(a, b, *targets):
        for t in targets:
            for k in range(a, min(b, n)):
                if src[k] != "\n":
                    t[k] = " "
    while i < n:
        ch, two = src[i], src[i:i + 2]
        if two == "//" and (i == 0 or src[i - 1] != ":"):
            j = src.find("\n", i)
            j = n if j < 0 else j
            wipe(i, j, keep, blank)
            i = j
        elif two == "/*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            wipe(i, j, keep, blank)
            i = j
        elif ch in "\"'":
            j = i + 1
            while j < n and src[j] != ch and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            wipe(i + 1, j, blank)
            i = j + 1
        elif ch == "`" or (ch == "}" and stack and stack[-1] == 0):
            if ch == "}":
                stack.pop()
            j = i + 1
            while j < n and src[j] != "`" and src[j:j + 2] != "${":
                j += 2 if src[j] == "\\" else 1
            wipe(i + 1, j, blank)
            if src[j:j + 2] == "${":
                stack.append(0)
                i = j + 2
            else:
                i = j + 1
        elif ch == "/" and re.search(r"(?:[(,=:\[!&|?{};\n]|\breturn)\s*$", "".join(blank[max(0, i - 12):i])):
            j, box = i + 1, False
            while j < n and src[j] != "\n" and (src[j] != "/" or box):
                box = True if src[j] == "[" else False if src[j] == "]" else box
                j += 2 if src[j] == "\\" else 1
            wipe(i + 1, j, blank)
            i = j + 1
        else:
            if stack and ch in "{}":
                stack[-1] += 1 if ch == "{" else -1
            i += 1
    return "".join(keep), "".join(blank)


def closing(blank, i):
    """Index just after the bracket that closes the one at i."""
    depth = 0
    for k in range(i, len(blank)):
        if blank[k] in "([{":
            depth += 1
        elif blank[k] in ")]}":
            depth -= 1
            if depth == 0:
                return k + 1
    return len(blank)


def body_at(blank, i):
    """The brace that opens a function body, given the index of its parameter bracket. A return type may hold braces too."""
    k, angle = closing(blank, i), 0
    while k < len(blank):
        ch = blank[k]
        if ch == "<":
            angle += 1
        elif ch == ">" and blank[k - 1] != "=":
            angle -= 1
        elif ch == "{":
            if angle <= 0 and not re.search(r"[:|&]\s*$", blank[max(0, k - 20):k]):
                return k
            k = closing(blank, k) - 1
        elif ch in ";}":
            return -1
        k += 1
    return -1


def statement_end(blank, i):
    k = i
    while k < len(blank):
        if blank[k] in "([{":
            k = closing(blank, k)
        elif blank[k] == ";" or (blank[k] == "\n" and re.match(r"\s*(?:export|const|let|var|function|async|class|import|\w+\.(?:get|post|put|patch|delete|use)\()", blank[k + 1:k + 60])):
            return k
        else:
            k += 1
    return k


class Door:
    def __init__(self, path, line, what, start, end, unit, extra=""):
        self.path, self.line, self.what, self.start, self.end, self.unit, self.extra = path, line, what, start, end, unit, extra
        self.gaps, self.who, self.touches = [], "", True


class Unit:
    """One JavaScript or TypeScript file."""

    def __init__(self, rel, src):
        self.rel, self.src = rel, src
        self.code, self.blank = mask(src)
        self.funcs = {}
        for m in re.finditer(r"(?:\bfunction\s*\*?\s*(\w+)\s*(?:<[^>(]*>)?\s*\()|(?:\b(?:const|let|var)\s+(\w+)\s*(?::[^=\n]+)?=\s*(?=[\w(]))", self.blank):
            name = m[1] or m[2]
            if m[1]:
                body = body_at(self.blank, m.end() - 1)
                end = closing(self.blank, body) if body >= 0 else m.end()
            else:
                end = statement_end(self.blank, m.end())
                if "=>" not in self.blank[m.end():end] and "function" not in self.blank[m.end():end] and not re.match(r"\w+\(", self.blank[m.end():]):
                    continue
            self.funcs.setdefault(name, (m.start(), end))
        self.imports = {}
        for m in re.finditer(r"import\s+([^;'\"]+?)\s+from\s+['\"]([^'\"]+)['\"]|(?:const|let|var)\s+(\{[^}]*\}|\w+)\s*=\s*require\(\s*['\"]([^'\"]+)['\"]", self.code):
            for name in re.findall(r"(\w+)\s*(?:,|\}|$)", m[1] or m[3]):
                self.imports[name] = m[2] or m[4]

    def line(self, i):
        return self.src.count("\n", 0, i) + 1


def js_doors(u):
    out, rel, blank, code = [], u.rel, u.blank, u.code
    name = pathlib.PurePosixPath(rel).name
    seen = set()

    def door(i, what, start, end, extra=""):
        if (start, what) not in seen:
            seen.add((start, what))
            out.append(Door(rel, u.line(i), what, start, end, u, extra))
    if re.fullmatch(r"route\.[cm]?[jt]sx?", name):
        url = "/" + "/".join(p for p in pathlib.PurePosixPath(rel).parts[:-1] if not p.startswith("(") and p not in ("src", "app"))
        for m in re.finditer(rf"export\s+(?:async\s+)?function\s+({VERBS})\b", blank):
            door(m.start(), f"{m[1]} {url}", *u.funcs.get(m[1], (m.start(), statement_end(blank, m.end()))))
        for m in re.finditer(rf"export\s+const\s+({VERBS})\s*(?::[^=\n]+)?=", blank):
            door(m.start(), f"{m[1]} {url}", m.start(), statement_end(blank, m.end()))
        for m in re.finditer(r"export\s*(?:const\s*)?\{([^}]*)\}", blank):
            for real, verb in re.findall(rf"(\w+)(?:\s+as\s+|\s*:\s*)?({VERBS})?\b", m[1]):
                verb = verb or (real if re.fullmatch(VERBS, real) else "")
                if verb and real in u.funcs:
                    door(m.start(), f"{verb} {url}", *u.funcs[real])
                elif verb:
                    door(m.start(), f"{verb} {url}", m.start(), m.end(), "handler comes from a library or another file")
    elif "/pages/api/" in "/" + rel:
        url = "/" + re.sub(r"^.*pages/|(?:/index)?\.\w+$", "", rel)
        m = re.search(r"export\s+default\s+(?:async\s+)?(?:function\b)?\s*(\w+)?", blank)
        if m:
            span = u.funcs.get(m[1] or "") or (m.start(), statement_end(blank, m.end()) if not re.search("function", m[0]) else closing(blank, body_at(blank, blank.find("(", m.start()))))
            door(m.start(), f"ANY {url}", *span)
    whole = re.match(r"\s*['\"]use server['\"]", code)
    for fn, (a, b) in u.funcs.items():
        inner = re.search(r"\{\s*['\"]use server['\"]", code[a:b])
        if inner or (whole and re.search(rf"export\s+(?:async\s+function\s+{fn}\b|const\s+{fn}\b)", blank[max(0, a - 16):a + len(fn) + 30])):
            door(a, f"action {fn}()", a, b)
    made = set(re.findall(r"\b(?:const|let|var)\s+(\w+)\s*(?::[^=\n]+)?=\s*(?:new\s+(?:OpenAPI)?Hono\b|new\s+Router\b|(?:express|[Ff]astify|(?:express\.|require\([^)]*\)\.)?Router)\s*\()", blank))
    for m in re.finditer(r"\b(\w+)\s*\.\s*(get|post|put|patch|delete|all)\s*\(\s*(['\"`])", blank):
        path = re.match(r"[^'\"`]*", code[m.end():])[0]
        if (m[1] in made or re.search(r"(?:^|_)(?:app|api|server|fastify|hono|r|routes?)$|rout(?:er|es)$|app$|api$", m[1], re.I)) and path.startswith(("/", "*")) and not re.search(r"\$\{|\?(?![/(]|$)|https?:", path):
            i = blank.index("(", m.start(2))
            if not re.search(r"=>|\bfunction\b|,\s*[A-Za-z_][\w.]*\s*[,)(]", blank[i:closing(blank, i)]):
                continue  # a client call such as api.get("/x"), not a door
            door(m.start(), f"{m[2].upper()} {path}", i, closing(blank, i), m[1])
    for m in re.finditer(r"\b(\w+)\s*\.\s*route\(\s*(['\"`])", blank):
        path, k = re.match(r"[^'\"`]*", code[m.end():])[0], closing(blank, blank.index("(", m.start()))
        while c := re.match(r"\s*\.\s*(get|post|put|patch|delete|all)\s*\(", blank[k:]):
            i = k + c.end() - 1
            door(i, f"{c[1].upper()} {path}", i, closing(blank, i), m[1])
            k = closing(blank, i)
    return out


CALL = re.compile(r"([A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)*)\s*(?:<[^<>()]*>)?\(")


class Project:
    def __init__(self, units):
        self.units = units
        self.where = {}
        for u in units:
            for fn in u.funcs:
                self.where.setdefault(fn, []).append(u)
        self.cache = {}

    def home(self, u, fn):
        """The file a function name comes from: this one, or the project file it is imported from."""
        if fn in u.funcs:
            return u
        src = u.imports.get(fn, "")
        if not src.startswith((".", "@/", "~/", "#", "src/", "$lib")):
            return None
        tail = re.sub(r"\.[cm]?[jt]sx?$", "", src).rstrip("/").split("/")[-1]
        for w in self.where.get(fn, []):
            p = pathlib.PurePosixPath(w.rel)
            if p.stem == tail or (p.stem == "index" and p.parent.name == tail) or tail in ("", ".", ".."):
                return w
        return None

    def text(self, u, span):
        return u.blank[span[0]:span[1]], u.code[span[0]:span[1]]

    def reach(self, u, span, depth=2, seen=None):
        """The handler plus the project functions it calls or names, two steps deep."""
        seen = set() if seen is None else seen
        parts = [(u, span)]
        if depth:
            for fn in sorted(set(re.findall(r"\b[A-Za-z_]\w{2,}\b", u.blank[span[0]:span[1]]))):
                if fn in seen or fn in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    continue
                home = self.home(u, fn)
                if home and home.funcs[fn] != span and not (home is u and home.funcs[fn][0] <= span[0] and home.funcs[fn][1] >= span[1]):
                    seen.add(fn)
                    parts += self.reach(home, home.funcs[fn], depth - 1, seen)
        return parts

    def who(self, u, span):
        """(state, words, position in this span): state is '', 'asked' or 'ok'."""
        blank, code = self.text(u, span)
        best = ("", "", 0)
        if m := re.search(r"\bif\s*\([^{;]*?(?:\b(?:req|request|locals|ctx|c)\.(?:user|auth|session|userId)\b|c\.get\(|\bauthorization\b|x-api-key|CRON_SECRET)", code, re.I):
            return "ok", "tests the caller in an if", m.start()
        names = [(m.start(), m[1].replace("?", "")) for m in CALL.finditer(blank)]
        # a middleware is handed over without brackets: app.get("/x", requireAuth, ...)
        names += [(m.start(), m[1]) for m in re.finditer(r"[(,\[]\s*([A-Za-z_][\w.]*)\s*(?=[,\])])", blank)]
        for pos, name in sorted(names):
            last = name.split(".")[-1]
            if name.endswith(".auth.getSession"):
                if not best[0]:
                    best = ("asked", "auth.getSession() only reads the cookie, use getClaims() or getUser()", pos)
                continue
            home = self.home(u, last) if "." not in name else None
            inside = home.blank[slice(*home.funcs[last])] if home and home.funcs[last] != span else ""
            named = is_check(name)
            deep = self.inner_check(home, last) if inside else ""
            if not named and not deep:
                continue
            if (named and STOPS.match(last)) or (deep == "ok" and REFUSES.search(inside)):
                return "ok", name, pos
            before = blank[max(0, pos - 220):pos]
            got = re.search(r"(?:const|let|var)\s+(\{[^;=]*\}|\[[^;=]*\]|\w+)\s*(?::[^=;]+)?=\s*(?:await\s+)?\(?$", before)
            vars_ = re.findall(r"\w+", got[1]) if got else []
            rest = blank[pos:]
            tested = any(re.search(rf"\bif\s*\([^;{{]*\b{v}\b|\b{v}\b[^;\n]*\?\?|!\s*{v}\b|\b{v}\b\s*\?[^.?]", rest) for v in vars_)
            if tested or re.search(r"\bif\s*\([^;{]*$", before) or re.search(r"\?\?\s*(?:\(\)\s*=>\s*)?\{?\s*throw", rest[:200]):
                return "ok", name, pos
            if not best[0] and named:
                best = ("asked", f"{name}() is called, the answer is never tested", pos)
        return best

    def inner_check(self, u, fn):
        key = (u.rel, fn)
        if key not in self.cache:
            self.cache[key] = False
            self.cache[key] = self.who(u, u.funcs[fn])[0]
        return self.cache[key]

    def mounts(self):
        """Files that are mounted behind a check: app.use("/api", requireAuth, router)."""
        out = {}
        for u in self.units:
            for m in re.finditer(r"\b\w+\.(?:use|route|register)\s*\(", u.blank):
                span = (m.end() - 1, closing(u.blank, m.end() - 1))
                state, name, _ = self.who(u, span)
                if state != "ok":
                    continue
                for ident in re.findall(r"\b[A-Za-z_]\w+\b", u.blank[span[0]:span[1]]):
                    if src := u.imports.get(ident):
                        tail = re.sub(r"\.\w+$", "", src.split("/")[-1])
                        for w in self.units:
                            p = pathlib.PurePosixPath(w.rel)
                            if src.startswith((".", "@/", "~/")) and (p.stem == tail or (p.stem == "index" and p.parent.name == tail)) and ident != name:
                                out[w.rel] = f"{name} at {u.rel}:{u.line(m.start())}"
        return out


def given_ids(head):
    """Ids a caller hands over in the brackets of an action, or as { params: { id } } of a route."""
    return {n for n in re.findall(r"\b(\w+)\s*(?=[,:}=?)])", head) if re.search(r"^(?:id|slug)$|\wId$|_id$", n)}


def judge(texts, hook, given=()):
    """Gaps other than WHO, from [(unit, blank, code)] of the handler and what it calls. given: ids among the handler's parameters."""
    gaps = []
    for n, (where, blank, code) in enumerate(texts):
        ids = set(given) if n == 0 else set()
        ids |= set(re.findall(r"(?:const|let|var)\s+(?:\{\s*)?(\w+)[^=;\n]*=\s*(?:await\s+)?[^;\n]*?(?:" + FROM_CALLER + ")", blank))
        for grp in re.findall(r"(?:const|let|var)\s+\{([^}]*)\}\s*(?::[^=;]+)?=\s*(?:await\s+)?[^;\n]*?(?:" + FROM_CALLER + ")", blank):
            ids |= set(re.findall(r"(\w+)\s*(?:,|$|=)", grp))
        caller = FROM_CALLER + ("|" + "|".join(rf"\b{re.escape(v)}\b" for v in sorted(ids)) if ids else "") + r"|\$\{\s*(?:id|\w+Id)\b"
        whole_body = r"(?:await\s+)?(?:req|request|c\.req|ctx\.request)\.(?:json\(\)|body\b(?!\.))"
        bodies = re.findall(r"(?:const|let|var)\s+(\w+)\s*(?::[^=;]+)?=\s*" + whole_body, blank)
        raw = "|".join([whole_body] + [rf"\b{b}\b(?![.\w?\[(])" for b in bodies])
        bound = re.search(OWNER.replace("|s\\b", ""), "") is None and re.search(
            r"(?:!==?|===?|\bin\b|includes\()[^;\n]*(?:" + OWNER + r")|(?:" + OWNER + r")[^;\n]*(?:!==?|===?)|\b(?:can|is|has|require|check|assert|ensure|verify)\w*"
            r"(?:Member|Owner|Access|Permission|Role|Admin|Tenant|Org|Workspace)\w*\(", re.sub(r"(?:!==?|===?)\s*(?:null|undefined|\"\s*\"|'\s*')", "", blank))
        for m in re.finditer(rf"\bnew\s+(?!\w*(?:Error|Response|Request|Headers|URL|Params|Date|Map|Set|Blob|Data)\b)[A-Z]\w*\(\s*(?:\{{\s*\.\.\.\s*)?(?:{raw})", blank) if re.search(r"\.save\(", blank) else ():
            gaps.append((where(m.start()), "BODY", "the whole request body goes into the write"))
        done = set()
        for m in re.finditer(DB, blank):
            a = max(blank.rfind(";", 0, m.start()), blank.rfind("{\n", 0, m.start()), blank.rfind("}\n", 0, m.start())) + 1
            b = m.end()
            while b < len(blank) and blank[b] not in ";" and not re.match(r"\n\s*(?:const|let|var|return|if|await|\})", blank[b:b + 40]):
                b = closing(blank, b) if blank[b] in "([{" else b + 1
            if a in done:
                continue
            done.add(a)
            st, raw_st, at = blank[a:b], code[a:b], where(m.start())
            if re.search(r"\b(?:Map|Set|Array|cache|headers|cookies|searchParams|formData|crypto|fs|stripe|openai|anthropic|resend)\b", st[:max(0, m.start() - a) + 1]) and not re.search(r"\b(?:db|prisma|supabase|sql|pool|client|knex|drizzle)\b", st):
                continue
            by_id = re.search(r"(?:\bid\b|\w+Id\b|_id\b|\bslug\b)", raw_st) and re.search(caller, st)
            if by_id and not re.search(OWNER, raw_st) and not bound and not hook:
                gaps.append((at, "WHOSE", "an id from the caller picks the row, nothing ties it to the caller"))
            if re.search(WRITE, raw_st) and re.search(rf"\.\.\.\s*(?:{raw})|\b(?:data|set|values)\s*:\s*(?:{raw})|\.(?:insert|update|upsert|values|set|create|insertOne)\(\s*\[?\s*(?:{raw})|\b(?:{'|'.join(bodies) or 'zz'})\s*\)$"
                                                    rf"|\.(?:findByIdAndUpdate|findOneAndUpdate|findOneAndReplace|updateOne|updateMany|replaceOne)\([^;]*,\s*(?:\{{\s*\$set\s*:\s*)?(?:{raw})\s*[,)}}]", st):
                gaps.append((at, "BODY", "the whole request body goes into the write"))
            lists = re.search(r"\.findMany\(|\.findAll\(|\.find\(\s*(?:\{[^{}]*\})?\s*\)|\.collection\([^)]*\)\.find\(|\bselect\b(?![^;]*\bcount\s*\()[^;]*\bfrom\b|\.select\(", raw_st, re.I)
            one = re.search(r"\b(?:take|limit|first|top)\b\s*[:(]?|\.(?:range|single|maybeSingle|findOne|limit|first|get)\(|\bLIMIT\b|\bhead\s*:|\.(?:insert|update|upsert|delete)\(|\bcount\s*\(|where\s+id\s*=|\.eq\(\s*['\"]id['\"]", raw_st, re.I)
            if lists and not one and not re.search(r"\.in\(|\bIN\s*\(|\bin\s*:", raw_st):
                gaps.append((at, "LIMIT", "a list with no limit"))
        for m in re.finditer(r"(?<![\w.])(fetch|axios(?:\.\w+)?)\s*(?:<[^();]*>)?\s*\(", blank):
            args = blank[m.end() - 1:closing(blank, m.end() - 1)]
            if not re.search(r"\bsignal\b|\btimeout\b", args):
                gaps.append((where(m.start()), "WAIT", f"{m[1]}() with no timeout"))
    return sorted(set(gaps), key=lambda g: (isinstance(g[0], str), g[0] if isinstance(g[0], int) else 0, str(g[0]), g[1]))


def js_audit(units):
    pr = Project(units)
    doors, mounted = [], pr.mounts()
    for u in units:
        found = js_doors(u)
        uses = []
        for m in re.finditer(r"\b(\w+)\.(?:use|addHook)\s*\(", u.blank):
            span = (m.end() - 1, closing(u.blank, m.end() - 1))
            state, name, _ = pr.who(u, span)
            path = re.match(r"\(\s*['\"`]([^'\"`]*)", u.code[span[0]:])
            if state == "ok" and not any(i in u.imports and not is_check(i) and re.search("rout", i, re.I) for i in re.findall(r"\w+", u.blank[slice(*span)])):
                uses.append((m[1], u.line(m.start()), path[1] if path else "", name))
        for d in found:
            span = (d.start, d.end)
            state, name, pos = pr.who(u, span)
            hook = bool(HOOK.search(d.what + "/" + u.rel))
            if state != "ok":
                for recv, line, prefix, nm in uses:
                    path, prefix = d.what.split(" ", 1)[1], prefix.rstrip("*").rstrip("/")
                    if recv == d.extra and line < d.line and (path == prefix or path.startswith(prefix + "/") or not prefix):  # /user does not cover /users
                        state, name, pos = "ok", f"{nm} at line {line}", 0
            if state != "ok" and u.rel in mounted:
                state, name, pos = "ok", mounted[u.rel], 0
            d.who = name if state == "ok" else ""
            blank = u.blank[d.start:d.end]
            w = next((x for x in re.finditer(WRITE, u.code[d.start:d.end]) if not re.search(r"[Hh]mac|[Hh]ash", u.code[d.start:d.start + x.end()].split("\n")[-1])), None)
            if d.extra.startswith("handler comes"):
                d.gaps.append((d.line, "WHO", "not read: " + d.extra))
            elif state == "asked":
                d.gaps.append((u.line(d.start + pos), "WHO", name))
            elif not state:
                d.gaps.append((d.line, "WHO", "no signature or secret check seen" if hook else "no check seen: anybody can call it"))
            elif pos and w and w.start() < pos:
                d.gaps.append((u.line(d.start + w.start()), "WHO", f"writes before {name} is asked"))
            texts = [(lambda i, v=v, a=s[0]: f"{v.rel}:{v.line(a + i)}" if v is not u else v.line(a + i), *pr.text(v, s)) for v, s in pr.reach(u, span)]
            d.touches = any(re.search(DB + "|" + WRITE + r"|(?<![\w.])(?:fetch|axios)\b", c) for _, _, c in texts) or d.what.startswith("action") or bool(d.extra.startswith("handler comes"))
            a = u.blank.find("(", d.start)
            head = u.blank[a:closing(u.blank, a)].split("=>")[0] if 0 <= a < d.end else ""
            if not d.what.startswith("action"):
                head = " ".join(f"{x}," for x in re.findall(r"\bparams\s*:\s*\{([^{}]*)\}", head))
            d.gaps += judge(texts, hook, given_ids(head))
            doors.append(d)
    return doors


def py_audit(rel, src):
    tree = ast.parse(src)
    doors, lines = [], src.splitlines()
    dotted = lambda n: ast.unparse(n) if isinstance(n, (ast.Name, ast.Attribute)) else ""
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def dep(n):
        """The name inside Depends(...) or Security(...) when it is a check."""
        for c in ast.walk(n):
            if isinstance(c, ast.Call) and dotted(c.func).split(".")[-1] in ("Depends", "Security") and c.args:
                nm = dotted(c.args[0].func if isinstance(c.args[0], ast.Call) else c.args[0])
                local = funcs.get(nm)
                if is_check(nm) or (local and any(isinstance(x, ast.Call) and is_check(dotted(x.func)) for x in ast.walk(local)) and "HTTPException" in ast.unparse(local)):
                    return nm
        return ""
    guard = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and any(k.arg == "dependencies" for k in n.value.keywords):
            nm = next((dep(k.value) for k in n.value.keywords if k.arg == "dependencies"), "")
            if nm:
                guard[dotted(n.targets[0])] = nm
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and any("before_request" in ast.unparse(x) for x in n.decorator_list):
            body = ast.unparse(n)
            if REFUSES.search(body) and re.search(r"user|session|token|auth", body):
                guard[dotted(n.decorator_list[0]).split(".")[0]] = f"{n.name} before each request"
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:  # two doors may share a name
        for deco in fn.decorator_list:
            if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute) and deco.func.attr in ("get", "post", "put", "patch", "delete", "route", "api_route")):
                continue
            path = next(iter([*deco.args[:1], *(k.value for k in deco.keywords if k.arg in ("path", "rule"))]), None)
            if not (isinstance(path, ast.Constant) and isinstance(path.value, str) and (path.value == "" or path.value.startswith("/"))):
                continue
            verb = deco.func.attr.upper()
            if verb in ("ROUTE", "API_ROUTE"):
                verb = next(("/".join(e.value for e in k.value.elts) for k in deco.keywords if k.arg == "methods" and isinstance(k.value, (ast.List, ast.Tuple))), "GET")
            path = path.value or '""'
            d = Door(rel, fn.lineno, f"{verb} {path}", 0, 0, None)
            hook = bool(HOOK.search(path + "/" + fn.name))
            names = [dep(a) for a in [*fn.args.defaults, *fn.args.kw_defaults, *(x.annotation for x in [*fn.args.args, *fn.args.kwonlyargs])] if a is not None]
            names += [dep(k.value) for k in deco.keywords if k.arg == "dependencies"]
            names += [nm for x in fn.decorator_list for nm in [dotted(x.func if isinstance(x, ast.Call) else x)] if x is not deco and is_check(nm)]
            who = next((n for n in names if n), "") or guard.get(dotted(deco.func.value), "")
            asked = None
            text = ast.unparse(fn)
            for c in ast.walk(fn):
                if who or not isinstance(c, ast.Call) or not is_check(dotted(c.func)) or c in ast.walk(deco):
                    continue
                nm = dotted(c.func)
                holder = next((s for s in ast.walk(fn) if isinstance(s, ast.Assign) and any(x is c for x in ast.walk(s.value))), None)
                var = dotted(holder.targets[0]) if holder else ""
                if STOPS.match(nm.split(".")[-1]) or (var and re.search(rf"\bif\b[^\n]*\b{re.escape(var)}\b", text)) or any(isinstance(s, ast.If) and any(x is c for x in ast.walk(s.test)) for s in ast.walk(fn)):
                    who = nm
                elif asked is None:
                    asked = (c.lineno, "WHO", f"{nm}() is called, the answer is never tested")
            if not who and re.search(r"\bif\b[^\n]*(?:current_user|g\.user|session|authorization|x-api-key|secret)", text, re.I):
                who = "tests the caller in an if"
            d.who = who
            if not who:
                d.gaps.append(asked or (fn.lineno, "WHO", "no signature or secret check seen" if hook else "no check seen: anybody can call it"))
            params = {a.arg for a in [*fn.args.args, *fn.args.kwonlyargs]}
            ids = {p for p in params if re.search(r"(?:^|_)(?:id|slug|uuid)$", p)}
            bound = re.search(rf"(?:!=|==)\s*[^\n]*(?:{OWNER})|(?:{OWNER})[^\n]*(?:!=|==)|(?:can|is|has|require|check|ensure|verify)_\w*(?:member|owner|access|permission|role)\w*\(", text)
            seen = set()
            for st in ast.walk(fn):
                if not isinstance(st, (ast.Assign, ast.Expr, ast.Return, ast.AnnAssign)) or st.lineno in seen or st.value is None:
                    continue
                t = ast.unparse(st)
                if not re.search(PY_DB + r"|\b(?:SELECT|INSERT INTO|UPDATE|DELETE FROM)\b|\.get\(\w+,", t):
                    continue
                seen.add(st.lineno)
                hit = any(re.search(rf"\b{re.escape(i)}\b", t) for i in ids) or (re.search(FROM_CALLER, t) and re.search(r"\bid\b|_id\b", t))
                if hit and not re.search(OWNER, t) and not bound and not hook:
                    d.gaps.append((st.lineno, "WHOSE", "an id from the caller picks the row, nothing ties it to the caller"))
                if re.search(r"\*\*\s*\w+(?:\.(?:dict|model_dump)\(\)|\.json\b|\.get_json\(\))?|\*\*request\.", t) and re.search(r"\b[A-Z]\w+\(\*\*|insert|update|create|values", t):
                    d.gaps.append((st.lineno, "BODY", "the whole request body goes into the write"))
                if re.search(r"\.all\(\)|\.scalars\(|\.fetchall\(|\.find\(|\bSELECT\b(?!\s*count)", t, re.I) and not re.search(r"\blimit\b|\.first\(|\.one|scalar_one|fetchone|paginate|\bid\s*=", t, re.I):
                    d.gaps.append((st.lineno, "LIMIT", "a list with no limit"))
            for c in ast.walk(fn):
                if isinstance(c, ast.Call) and re.match(r"requests\.(?:get|post|put|patch|delete|request)$", dotted(c.func)) and not any(k.arg == "timeout" for k in c.keywords):
                    d.gaps.append((c.lineno, "WAIT", "requests has no timeout unless you give one"))
            for x in fn.body:
                if isinstance(x, ast.Expr) and isinstance(x.value, ast.Call) and "model_dump" in ast.unparse(x) and "setattr" in ast.unparse(x):
                    d.gaps.append((x.lineno, "BODY", "the whole request body goes into the write"))
            for x in ast.walk(fn):
                if isinstance(x, ast.For) and "setattr(" in ast.unparse(x) and re.search(r"model_dump|\.dict\(|\.json", ast.unparse(x.iter)):
                    d.gaps.append((x.lineno, "BODY", "every field of the body is set on the row"))
            d.touches = bool(re.search(PY_DB + r"|\b(?:SELECT|INSERT INTO|UPDATE|DELETE FROM)\b|requests\.|httpx\.", text))
            d.gaps = sorted(set(d.gaps), key=lambda g: (g[1] != "WHO", g[0]))
            doors.append(d)
    return doors


def sample(more: list[str]) -> int:
    """The invented app. Next.js wants a folder called [id]. The crew's hub refuses such a name, so it is by-id in the skill."""
    kept = pathlib.Path(__file__).resolve().with_name("sample-app")
    if not kept.is_dir():
        print(f"NOTHING READ: no folder at {kept}")
        return 2
    with tempfile.TemporaryDirectory() as t:
        app = pathlib.Path(shutil.copytree(kept, pathlib.Path(t, "app")))
        doors = app / "app/api/invoices"
        (doors / "by-id").rename(doors / "[id]")
        return main([str(app), *more])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app", nargs="?", help="folder of your app")
    ap.add_argument("--all", action="store_true", help="list doors with nothing missing too")
    ap.add_argument("--sample", action="store_true", help="read the invented app instead of yours")
    args = ap.parse_args(argv)
    if args.sample == bool(args.app):
        ap.error("give the folder of your app, or --sample alone")
    if args.sample:
        return sample(["--all"] if args.all else [])
    root = pathlib.Path(args.app)
    if not root.is_dir():
        print(f"NOTHING READ: no folder at {root}")
        return 2
    units, doors, unread, count = [], [], [], 0
    other = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        folders = p.relative_to(root).parts[:-1]
        if "app" in folders and re.fullmatch(r"route\.[cm]?[jt]sx?", p.name):
            folders = folders[:folders.index("app")]  # app/api/test/route.ts is a door, whatever its folder is called
        if not p.is_file() or set(folders) & SKIP or p.name.endswith((".d.ts", ".min.js")) or re.search(r"\.(?:test|spec|stories|config)\.\w+$|^test_|_test\.py$", p.name):
            continue
        if p.suffix in (".rb", ".php", ".go", ".rs", ".java", ".kt", ".cs", ".ex"):
            other[p.suffix] = other.get(p.suffix, 0) + 1
        if p.suffix not in JS and p.suffix != ".py":
            continue
        try:
            src = p.read_text(encoding="utf-8-sig")
            if len(src) > 400_000:
                raise ValueError("over 400,000 characters")
            count += 1
            if p.suffix == ".py":
                doors += py_audit(rel, src)
                if p.name == "urls.py" or "djangorestframework" in src:
                    other["Django urls.py"] = other.get("Django urls.py", 0) + 1
            else:
                units.append(Unit(rel, src))
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError, RecursionError) as e:
            unread.append(f"{rel} ({type(e).__name__}: {str(e)[:60]})")
    doors += js_audit(units)
    edge = next((u for u in units if re.fullmatch(r"(?:src/)?(?:middleware|proxy)\.[jt]s", u.rel)), None)
    for note in unread:
        print(f"NOT READ: {note}")
    if other:
        print("NOT READ: " + ", ".join(f"{n} {k} file{'' if n == 1 else 's'}" for k, n in sorted(other.items())) + " (this script does not know them)")
    if not doors:
        print(f"NOTHING READ: {count} files looked at, no route found. Next.js, Express style, FastAPI and Flask are known. This is not an all clear.")
        return 2
    order = {"WHO": 0, "WHOSE": 1, "BODY": 2, "LIMIT": 3, "WAIT": 4}
    quiet, shared = [], {}
    for d in doors:
        if not d.touches and d.gaps and all(g[1] == "WHO" for g in d.gaps) and not HOOK.search(d.what):
            quiet.append(d)
        for g in [g for g in d.gaps if isinstance(g[0], str) and g[1] in ("LIMIT", "WAIT")]:
            d.gaps.remove(g)
            shared.setdefault(g, set()).add(d.what)
    loud = [d for d in doors if d not in quiet]
    loud.sort(key=lambda d: (min((order[g[1]] for g in d.gaps), default=9), -len(d.gaps), d.path, d.line))
    bad = [d for d in loud if d.gaps]
    total = {k: sum(any(g[1] == k for g in d.gaps) for d in loud) for k in order}
    print(f"{len(doors)} doors in {len({d.path for d in doors})} files. " + ", ".join(f"{k} {n}" for k, n in total.items()) + "\n")
    for d in loud:
        if not d.gaps and not args.all:
            continue
        print(f"{d.what}  ({d.path}:{d.line})" + (f"  checked by {d.who}" if d.who else ""))
        for line, kind, text in d.gaps:
            print(f"  {kind:<6}{'line ' + str(line) if isinstance(line, int) else line}: {text}")
    if shared:
        print("\nIn helpers that doors share:")
        for (line, kind, text), users in sorted(shared.items(), key=lambda x: (-len(x[1]), x[0])):
            print(f"  {kind:<6}{line}: {text} ({len(users)} door{'' if len(users) == 1 else 's'})")
    if quiet:
        print(f"\nOpen to anybody, no data seen behind it ({len(quiet)}): " + ", ".join(d.what for d in quiet))
    if edge:
        print(f"\n{edge.rel} exists. It may guard pages, but each door must check by itself: actions and new paths slip past it.")
    print(f"\n{len(loud) - len(bad)} of {len(doors)} doors checked and with nothing missing seen. Not seen is not proven: open each line, and check your database rules.")
    return 1 if bad or shared else 0


if __name__ == "__main__":
    sys.exit(main())
