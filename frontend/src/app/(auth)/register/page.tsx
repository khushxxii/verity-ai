import type { Metadata } from "next";

import { RegisterForm } from "@/components/layout/register-form";

export const metadata: Metadata = { title: "Create an account" };

export default function RegisterPage() {
  return <RegisterForm />;
}
