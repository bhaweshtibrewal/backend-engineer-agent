import { db } from "@/lib/db";
import { requireUser } from "@/lib/auth";

export async function GET() {
  const user = await requireUser();
  const rows = await db.invoice.findMany({ where: { userId: user.id } });
  return Response.json(rows);
}

export async function POST(req: Request) {
  const user = await requireUser();
  const { amount } = await req.json();
  const rate = await fetch("https://rates.example/eur");
  const row = await db.invoice.create({ data: { amount: Number(amount), userId: user.id, rate: await rate.text() } });
  return Response.json(row, { status: 201 });
}
