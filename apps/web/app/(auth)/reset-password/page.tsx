"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/card";

const schema = z
  .object({
    password: z
      .string()
      .min(10, "Use at least 10 characters.")
      .refine((value) => /[a-z]/.test(value) && /[A-Z]/.test(value), "Mix upper and lower case letters.")
      .refine((value) => /\d/.test(value), "Include at least one number."),
    confirm: z.string().min(1, "Confirm your password."),
  })
  .refine((values) => values.password === values.confirm, {
    path: ["confirm"],
    message: "Passwords do not match.",
  });

type Values = z.infer<typeof schema>;

function ResetForm() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const router = useRouter();
  const { toast } = useToast();
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { password: "", confirm: "" } });

  const onSubmit = async (values: Values) => {
    setFormError(null);
    if (!token) {
      setFormError("The reset link is missing its token. Request a new link.");
      return;
    }
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: { token, new_password: values.password },
      });
      toast({ title: "Password updated", description: "Sign in with your new password.", variant: "success" });
      router.replace("/login");
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "The password could not be reset.");
    }
  };

  return (
    <div>
      <Link href="/login" className="mb-6 inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to sign in
      </Link>
      <h1 className="text-2xl font-bold tracking-tight">Choose a new password</h1>
      <p className="mt-1.5 text-sm text-muted-foreground">
        This link is single-use. All existing refresh sessions remain revoked after a reset.
      </p>

      <form onSubmit={handleSubmit(onSubmit)} className="mt-7 space-y-4" noValidate>
        <div>
          <Label htmlFor="password">New password</Label>
          <Input id="password" type="password" autoComplete="new-password" {...register("password")} />
          <FieldError>{errors.password?.message}</FieldError>
        </div>
        <div>
          <Label htmlFor="confirm">Confirm new password</Label>
          <Input id="confirm" type="password" autoComplete="new-password" {...register("confirm")} />
          <FieldError>{errors.confirm?.message}</FieldError>
        </div>
        {formError ? (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</div>
        ) : null}
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          <ShieldCheck className="h-4 w-4" /> Update password
        </Button>
      </form>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<div className="h-80 animate-pulse rounded-xl bg-muted" />}>
      <ResetForm />
    </Suspense>
  );
}
