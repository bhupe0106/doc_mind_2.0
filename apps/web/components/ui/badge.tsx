import * as React from "react";
import { cn } from "@/lib/utils";

const styles: Record<string, string> = {
  default: "bg-muted text-muted-foreground",
  primary: "bg-indigo-50 text-indigo-700 ring-1 ring-inset ring-indigo-100",
  success: "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-100",
  warning: "bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-100",
  danger: "bg-red-50 text-red-700 ring-1 ring-inset ring-red-100",
  outline: "border border-border text-muted-foreground",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: keyof typeof styles;
}

export function Badge({ className, variant = "default", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold tracking-wide",
        styles[variant],
        className,
      )}
      {...props}
    />
  );
}

export function StatusBadge({ status }: { status: string }) {
  const variant =
    status === "indexed" || status === "succeeded" || status === "ok"
      ? "success"
      : status === "failed" || status === "error"
        ? "danger"
        : status === "processing" || status === "uploading" || status === "queued" || status === "running"
          ? "warning"
          : "default";
  return <Badge variant={variant}>{status.replace(/_/g, " ")}</Badge>;
}
