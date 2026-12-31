"use server";
import { auth } from "@/lib/next-auth";
import { db } from "@/lib/db";

export async function renameTeam(teamName: string) {
  const session = await auth();
  await db.team.update({ where: { id: session.user.teamId }, data: { name: teamName } });
}

export async function deleteProject(formData: FormData) {
  const id = formData.get("id") as string;
  await db.project.delete({ where: { id } });
}
