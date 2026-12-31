import { db } from "@/lib/db";
import { requireUser } from "@/lib/auth";

export async function GET(req: Request) {
  const user = await requireUser();
  const notes = await db.note.findMany({ where: { userId: user.id }, take: 50 });
  return Response.json(notes);
}
