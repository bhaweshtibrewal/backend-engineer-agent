import { cookies } from "next/headers";
import { getSession } from "./session";

export async function requireUser() {
  const session = await getSession(cookies());
  if (!session) throw new Error("Unauthorized");
  return session.user;
}
