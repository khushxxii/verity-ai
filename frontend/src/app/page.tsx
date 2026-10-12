import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export default async function Home() {
  // Only a shortcut: the API decides whether the session is valid.
  const signedIn = (await cookies()).has("verity_session");
  redirect(signedIn ? "/dashboard" : "/login");
}
