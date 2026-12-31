import { db } from "@/lib/db";
import { requireUser } from "@/lib/auth";

export async function GET(req: Request, { params }: { params: { id: string } }) {
  await requireUser();
  const invoice = await db.invoice.findUnique({ where: { id: params.id } });
  return Response.json(invoice);
}

export async function PATCH(req: Request, { params }: { params: { id: string } }) {
  const user = await requireUser();
  const body = await req.json();
  const invoice = await db.invoice.update({ where: { id: params.id, userId: user.id }, data: body });
  return Response.json(invoice);
}
