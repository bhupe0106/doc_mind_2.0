"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, MailCheck, XCircle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";

function VerifyEmail() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [state, setState] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [message, setMessage] = useState("");
  const started = useRef(false);

  const verify = async () => {
    if (!token) {
      setState("error");
      setMessage("The verification link is missing its token.");
      return;
    }
    setState("loading");
    try {
      const result = await api<{ message: string }>("/auth/verify-email", {
        method: "POST",
        body: { token },
      });
      setMessage(result.message);
      setState("success");
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : "Verification failed.");
      setState("error");
    }
  };

  useEffect(() => {
    if (started.current || !token) return;
    started.current = true;
    void verify();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  return (
    <div className="text-center">
      <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-indigo-50 text-indigo-600">
        {state === "success" ? (
          <CheckCircle2 className="h-7 w-7 text-emerald-600" />
        ) : state === "error" ? (
          <XCircle className="h-7 w-7 text-red-600" />
        ) : (
          <MailCheck className="h-7 w-7" />
        )}
      </div>
      <h1 className="mt-5 text-2xl font-bold tracking-tight">Email verification</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {state === "idle" || state === "loading"
          ? "Validating your verification token…"
          : message}
      </p>
      <div className="mt-7 flex flex-col gap-2">
        {state === "error" && token ? (
          <Button onClick={verify}>Try again</Button>
        ) : null}
        <Link
          href={state === "success" ? "/dashboard" : "/login"}
          className="inline-flex h-10 items-center justify-center rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-muted"
        >
          {state === "success" ? "Continue to dashboard" : "Back to sign in"}
        </Link>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<div className="h-64 animate-pulse rounded-xl bg-muted" />}>
      <VerifyEmail />
    </Suspense>
  );
}
