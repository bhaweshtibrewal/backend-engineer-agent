"""Planted gaps in small invented apps. The audit must see each one and stay quiet on the safe twin."""
import contextlib
import importlib.util
import io
import pathlib
import tempfile

BASE = pathlib.Path(__file__).resolve().parent.parent / "skills/backend-engineer-agent/scripts"
spec = importlib.util.spec_from_file_location("route_audit", BASE / "route_audit.py")
ra = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ra)


def run(files, *extra):
    with tempfile.TemporaryDirectory() as d:
        for name, text in files.items():
            p = pathlib.Path(d) / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ra.main([d, *extra])
        return code, out.getvalue()


def test_sample_app_finds_every_planted_gap():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = ra.main(["--sample"])
    text = out.getvalue()
    assert code == 1 and "8 doors in 5 files. WHO 3, WHOSE 2, BODY 1, LIMIT 1, WAIT 1" in text, text
    assert "/api/notes" not in text  # the clean one stays quiet
    assert "(app/api/invoices/[id]/route.ts:4)" in text and "by-id" not in text  # the name Next.js needs is back


def test_real_projects_keep_their_odd_folder_names():
    door = "export async function DELETE(req, { params }) { await db.row.delete({ where: { id: params.id } }); return new Response(); }\n"
    names = ["app/api/rows/[id]/route.ts", "app/api/files/[...path]/route.ts", "app/(shop)/api/cart/[[...item]]/route.ts"]
    code, out = run({n: door for n in names})
    assert code == 1 and all(f"({n}:1)" in out for n in names), out


def test_express_middleware_router_and_mount():
    code, out = run({"server.js": """
const express = require('express'); const { requireAuth } = require('./auth'); const admin = require('./routes/admin');
const app = express();
app.get('/health', (req, res) => res.send('ok'));
app.get('/orders/:id', async (req, res) => { const o = await db.order.findUnique({ where: { id: req.params.id } }); res.json(o); });
app.delete('/me', requireAuth, async (req, res) => { await db.user.delete({ where: { id: req.user.id } }); res.end(); });
app.use('/admin', requireAuth, admin);
app.route('/teams').post(async (req, res) => { await db.team.create({ data: { ...req.body } }); res.end(); });
""", "auth.js": "function requireAuth(req, res, next) { if (!req.user) return res.status(401).end(); next(); }\nmodule.exports = { requireAuth };",
                     "routes/admin.js": "const router = require('express').Router();\nrouter.get('/users', async (req, res) => res.json(await db.user.findMany({ take: 20 })));\nmodule.exports = router;"}, "--all")
    assert code == 1, out
    assert "GET /orders/:id  (server.js:5)\n  WHO" in out and "WHOSE line 5" in out, out
    assert "DELETE /me  (server.js:6)  checked by requireAuth" in out, out
    assert "POST /teams" in out and "BODY  line 8" in out, out
    assert "GET /users  (routes/admin.js:2)  checked by requireAuth at server.js:7" in out, out
    assert "Open to anybody, no data seen behind it (1): GET /health" in out, out


def test_a_client_call_is_not_a_door():
    code, out = run({"client.ts": "export const f = (id) => api.get(`/v1/projects/${id}`);\nexport const g = () => api.get('/me');"})
    assert code == 2 and "NOTHING READ" in out, out


def test_fastapi_and_flask():
    code, out = run({"main.py": '''
from fastapi import FastAPI, Depends, HTTPException
import requests
app = FastAPI()
@app.get("/files/{file_id}")
def read(file_id: int, db=Depends(get_db)):
    return db.query(File).filter(File.id == file_id).first()
@app.get("/files")
def mine(user=Depends(get_current_user), db=Depends(get_db)):
    return db.query(File).filter(File.owner_id == user.id).all()
@app.put("/files/{file_id}")
def put(file_id: int, body: FileIn, user=Depends(get_current_user), db=Depends(get_db)):
    f = db.query(File).filter(File.id == file_id, File.owner_id == user.id).first()
    for k, v in body.model_dump().items():
        setattr(f, k, v)
    requests.post("https://hook.example", json={"id": file_id})
    return f
''', "shop.py": '''
from flask import Flask, request
shop = Flask(__name__)
@shop.route("/cart", methods=["POST"])
@login_required
def cart():
    db.session.execute(insert(Cart).values(**request.get_json()))
    return "ok"
'''})
    assert code == 1, out
    assert "GET /files/{file_id}  (main.py:6)\n  WHO" in out and "WHOSE line 7" in out, out
    assert "GET /files  (main.py:9)  checked by get_current_user\n  LIMIT line 10" in out, out
    assert "every field of the body is set" in out and "requests has no timeout" in out, out
    assert "POST /cart  (shop.py:6)  checked by login_required\n  BODY" in out, out


def test_cookie_only_session_and_write_before_check():
    code, out = run({"app/api/a/route.ts": """
export async function POST(req: Request) {
  const { data } = await supabase.auth.getSession();
  await supabase.from("notes").insert({ text: "x" });
}""", "app/api/b/route.ts": """
export async function POST(req: Request): Promise<{ ok: boolean }> {
  await db.log.create({ data: { at: 1 } });
  const user = await currentUser();
  if (!user) return new Response("no", { status: 401 });
}"""})
    assert "only reads the cookie" in out and "writes before currentUser is asked" in out, out


def test_words_in_comments_and_strings_do_not_count_as_a_check():
    code, out = run({"app/api/c/route.ts": """
// TODO requireUser() here
export async function DELETE(req: Request, { params }) {
  const note = "call requireUser() first, she said \\"soon\\"";
  await db.note.delete({ where: { id: params.id } });
}"""})
    assert code == 1 and "no check seen" in out, out


def test_a_webhook_wants_a_signature():
    good = """
export async function POST(req: Request) {
  const event = stripe.webhooks.constructEvent(await req.text(), req.headers.get("stripe-signature"), secret);
  await db.order.update({ where: { id: event.data.object.metadata.orderId }, data: { status: "paid" } });
}"""
    assert run({"app/api/webhooks/stripe/route.ts": good})[0] == 0
    code, out = run({"app/api/webhooks/stripe/route.ts": good.replace("stripe.webhooks.constructEvent(await req.text(), req.headers.get(\"stripe-signature\"), secret)", "await req.json()")})
    assert code == 1 and "no signature or secret check seen" in out, out


def test_empty_missing_unreadable_and_unknown():
    assert run({})[0] == 2
    assert ra.main(["/no/such/folder"]) == 2
    code, out = run({"bad.py": "def (", "x.ts": b"\xff\xfe\x00bad", "main.go": "package main"})
    assert code == 2 and "NOT READ: bad.py" in out and "x.ts" in out and "1 .go file" in out and "NOTHING READ" in out, out


def test_nothing_missing_is_still_not_an_all_clear():
    code, out = run({"app/api/n/route.ts": "export async function GET() {\n  const user = await requireUser();\n  return db.note.findMany({ where: { userId: user.id }, take: 5 });\n}"})
    assert code == 0 and "Not seen is not proven" in out, out
