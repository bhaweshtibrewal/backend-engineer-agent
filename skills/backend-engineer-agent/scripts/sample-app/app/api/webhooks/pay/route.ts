import { db } from "@/lib/db";

export async function POST(req: Request) {
  const event = await req.json();
  await db.invoice.update({ where: { id: event.invoiceId }, data: { status: "paid" } });
  return new Response("ok");
}
