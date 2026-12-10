import Link from "next/link";
import { BadgeCheck, FileSearch, ShieldCheck, Sparkles } from "lucide-react";
import { Logo } from "@/components/brand";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_1.05fr]">
      <div className="flex flex-col px-6 py-8 sm:px-10">
        <Link href="/" className="w-fit">
          <Logo />
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-md">{children}</div>
        </div>
        <p className="text-center text-xs text-muted-foreground">
          <Link href="/" className="hover:text-foreground">Back to home</Link>
        </p>
      </div>

      <div className="relative hidden overflow-hidden bg-gradient-to-br from-indigo-600 via-indigo-700 to-slate-900 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="absolute -right-24 -top-24 h-80 w-80 rounded-full bg-sky-400/20 blur-3xl" />
        <div className="absolute -bottom-32 -left-20 h-96 w-96 rounded-full bg-fuchsia-400/10 blur-3xl" />
        <div className="relative">
          <span className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold ring-1 ring-inset ring-white/20">
            <Sparkles className="h-3.5 w-3.5" /> Document intelligence, verified
          </span>
          <h1 className="mt-6 max-w-md text-4xl font-bold leading-tight tracking-tight">
            Answers that point back to the page they came from.
          </h1>
          <p className="mt-4 max-w-md text-sm leading-7 text-indigo-100">
            Hybrid retrieval, reranking and citation validation in one workspace. Upload a PDF
            and follow every claim to its source chunk.
          </p>
        </div>

        <div className="relative space-y-4">
          {[
            {
              icon: FileSearch,
              title: "Hybrid retrieval",
              body: "Dense + sparse candidates fused with reciprocal rank fusion.",
            },
            {
              icon: BadgeCheck,
              title: "Validated citations",
              body: "Only markers that match retrieved chunks survive.",
            },
            {
              icon: ShieldCheck,
              title: "Workspace isolation",
              body: "Every query is scoped before data is read.",
            },
          ].map((item) => (
            <div key={item.title} className="flex items-start gap-3 rounded-xl bg-white/10 p-4 ring-1 ring-inset ring-white/10">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/10">
                <item.icon className="h-4.5 w-4.5" />
              </span>
              <div>
                <p className="text-sm font-semibold">{item.title}</p>
                <p className="mt-0.5 text-xs text-indigo-200">{item.body}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
