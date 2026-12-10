"use client";

import { useState } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowLeft, KeyRound, MailCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/card";

const schema = z.object({
  email: z.string().min(1, "Email is required.").email("Enter a valid email address."),
});

type Values = z.infer<typeof schema>;

export default function ForgotPasswordPage() {
  const [sent, setSent] = useState<string | null>(null);
  const [devToken, setDevToken] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "" } });

  const onSubmit = async (values: Values) => {
    setFormError(null);
    try {
      const result = await api<{ message: string; dev_token: string | null }>("/auth/forgot-password", {
        method: "POST",
        body: { email: values.email.trim().toLowerCase() },
      });
      setSent(result.message);
      setDevToken(result.dev_token);
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "The request could not be sent.");
    }
  };

  return (
    <div>
      <Link href="/login" className="mb-6 inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to sign in
      </Link>
      <h1 className="text-2xl font-bold tracking-tight">Reset your password</h1>
      <p className="mt-1.5 text-sm text-muted-foreground">
        Enter the email linked to your account. If it exists, we will send a single-use reset link.
      </p>

      {sent ? (
        <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
            <MailCheck className="h-4 w-4" /> Check your inbox
          </div>
          <p className="mt-1 text-xs leading-5 text-emerald-700">{sent}</p>
          {devToken ? (
            <div className="mt-3 rounded-lg border border-emerald-200 bg-white p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-700">
                Local development token
              </p>
              <Link
                href={`/reset-password?token=${encodeURIComponent(devToken)}`}
                className="mt-1 block break-all text-xs font-medium text-primary hover:underline"
              >
                Continue to reset password →
              </Link>
            </div>
          ) : null}
        </div>
      ) : (
        <form onSubmit={handleSubmit(onSubmit)} className="mt-7 space-y-4" noValidate>
          <div>
            <Label htmlFor="email">Work email</Label>
            <Input id="email" type="email" autoComplete="email" placeholder="you@company.com" {...register("email")} />
            <FieldError>{errors.email?.message}</FieldError>
          </div>
          {formError ? (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</div>
          ) : null}
          <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
            <KeyRound className="h-4 w-4" /> Send reset link
          </Button>
        </form>
      )}
    </div>
  );
}
