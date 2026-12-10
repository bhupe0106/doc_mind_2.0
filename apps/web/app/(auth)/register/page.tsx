"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { CheckCircle2, Eye, EyeOff, UserPlus } from "lucide-react";
import { useAuth } from "@/components/providers";
import { ApiError } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/card";

const schema = z
  .object({
    fullName: z.string().trim().min(1, "Your name is required.").max(120),
    email: z.string().min(1, "Email is required.").email("Enter a valid email address."),
    password: z
      .string()
      .min(10, "Use at least 10 characters.")
      .max(128)
      .refine((value) => /[a-z]/.test(value) && /[A-Z]/.test(value), "Mix upper and lower case letters.")
      .refine((value) => /\d/.test(value), "Include at least one number."),
    confirm: z.string().min(1, "Confirm your password."),
  })
  .refine((values) => values.password === values.confirm, {
    path: ["confirm"],
    message: "Passwords do not match.",
  });

type Values = z.infer<typeof schema>;

export default function RegisterPage() {
  const { register: registerAccount } = useAuth();
  const router = useRouter();
  const { toast } = useToast();
  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { fullName: "", email: "", password: "", confirm: "" },
  });
  const password = watch("password") ?? "";

  const onSubmit = async (values: Values) => {
    setFormError(null);
    try {
      await registerAccount(values.email.trim().toLowerCase(), values.password, values.fullName.trim());
      toast({
        title: "Workspace created",
        description: "Your personal workspace is ready. Upload a document to begin.",
        variant: "success",
      });
      router.replace("/dashboard");
    } catch (error) {
      setFormError(
        error instanceof ApiError ? error.message : "Account creation failed. Please try again.",
      );
    }
  };

  const rules = [
    { label: "At least 10 characters", valid: password.length >= 10 },
    { label: "Upper and lower case", valid: /[a-z]/.test(password) && /[A-Z]/.test(password) },
    { label: "At least one number", valid: /\d/.test(password) },
  ];

  return (
    <div>
      <h1 className="text-2xl font-bold tracking-tight">Create your workspace</h1>
      <p className="mt-1.5 text-sm text-muted-foreground">
        A personal workspace is provisioned automatically. Invite teammates later.
      </p>

      <form onSubmit={handleSubmit(onSubmit)} className="mt-7 space-y-4" noValidate>
        <div>
          <Label htmlFor="fullName">Full name</Label>
          <Input id="fullName" autoComplete="name" placeholder="Ada Lovelace" {...register("fullName")} />
          <FieldError>{errors.fullName?.message}</FieldError>
        </div>

        <div>
          <Label htmlFor="email">Work email</Label>
          <Input id="email" type="email" autoComplete="email" placeholder="you@company.com" {...register("email")} />
          <FieldError>{errors.email?.message}</FieldError>
        </div>

        <div>
          <Label htmlFor="password">Password</Label>
          <div className="relative">
            <Input
              id="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              placeholder="Create a strong password"
              className="pr-10"
              {...register("password")}
            />
            <button
              type="button"
              onClick={() => setShowPassword((value) => !value)}
              aria-label={showPassword ? "Hide password" : "Show password"}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            {rules.map((rule) => (
              <span
                key={rule.label}
                className={`flex items-center gap-1 text-[11px] font-medium ${rule.valid ? "text-emerald-600" : "text-muted-foreground"}`}
              >
                <CheckCircle2 className={`h-3 w-3 ${rule.valid ? "opacity-100" : "opacity-40"}`} />
                {rule.label}
              </span>
            ))}
          </div>
          <FieldError>{errors.password?.message}</FieldError>
        </div>

        <div>
          <Label htmlFor="confirm">Confirm password</Label>
          <Input id="confirm" type="password" autoComplete="new-password" {...register("confirm")} />
          <FieldError>{errors.confirm?.message}</FieldError>
        </div>

        {formError ? (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            {formError}
          </div>
        ) : null}

        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          <UserPlus className="h-4 w-4" /> Create account
        </Button>
        <p className="text-center text-[11px] leading-5 text-muted-foreground">
          By creating an account you agree to use the workspace responsibly. Documents are only
          visible to members of the workspaces you join.
        </p>
      </form>

      <p className="mt-6 text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="font-semibold text-primary hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
