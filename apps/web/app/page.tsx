import Link from "next/link";
import {
  ArrowRight,
  BadgeCheck,
  BookOpenCheck,
  BrainCircuit,
  FileSearch,
  GitCompareArrows,
  Layers,
  LockKeyhole,
  MessageSquareText,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { Logo } from "@/components/brand";

const capabilities = [
  {
    icon: FileSearch,
    title: "Hybrid retrieval",
    body: "Dense semantic search and sparse keyword search are fused with reciprocal rank fusion, then reranked before anything reaches the model.",
  },
  {
    icon: BadgeCheck,
    title: "Validated citations",
    body: "Every [n] marker is checked against retrieved chunks. Invalid references are removed, and each citation opens the exact source passage and page.",
  },
  {
    icon: BrainCircuit,
    title: "Provider agnostic",
    body: "Groq is the default, with OpenAI and Ollama adapters plus a deterministic extractive baseline for offline verification.",
  },
  {
    icon: Layers,
    title: "Seven formats",
    body: "PDF, DOCX, TXT, CSV, XLSX, PNG and JPG are parsed into page-aware, section-aware chunks with duplicate detection.",
  },
  {
    icon: GitCompareArrows,
    title: "AI Studio",
    body: "Executive summaries, document comparison, quizzes, flashcards and structured extraction share the same retrieval context.",
  },
  {
    icon: ShieldCheck,
    title: "Workspace isolation",
    body: "Argon2 passwords, rotating refresh cookies, role-based access and workspace-scoped queries prevent cross-tenant retrieval.",
  },
];

const workflow = [
  {
    icon: UploadCloud,
    title: "Upload",
    body: "Drop a PDF or Office file. Checksums detect duplicates and the pipeline reports progress.",
  },
  {
    icon: Layers,
    title: "Index",
    body: "Text is parsed by page, chunked with overlap, embedded densely and sparsely, and stored with tenant metadata.",
  },
  {
    icon: MessageSquareText,
    title: "Ask",
    body: "Questions stream over SSE with retrieval metadata, grounded answers and inline citation links.",
  },
  {
    icon: BookOpenCheck,
    title: "Verify",
    body: "Open the cited chunk or the original file, leave feedback and export the conversation with sources.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-lg">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm font-medium text-muted-foreground md:flex">
            <a href="#capabilities" className="hover:text-foreground">Capabilities</a>
            <a href="#workflow" className="hover:text-foreground">How it works</a>
            <a href="#security" className="hover:text-foreground">Security</a>
          </nav>
          <div className="flex items-center gap-2">
            <Link
              href="/login"
              className="rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
            >
              Start free <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      <main>
        <section className="relative overflow-hidden px-5 pb-20 pt-16 sm:pt-24">
          <div className="mx-auto grid max-w-6xl items-center gap-12 lg:grid-cols-[1.05fr_0.95fr]">
            <div className="animate-fade-up">
              <span className="inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
                <Sparkles className="h-3.5 w-3.5" />
                Hybrid RAG · grounded citations · workspace isolation
              </span>
              <h1 className="mt-5 text-4xl font-bold leading-[1.08] tracking-tight sm:text-5xl lg:text-6xl">
                Ask your documents.
                <span className="block bg-gradient-to-r from-indigo-600 via-indigo-500 to-sky-500 bg-clip-text text-transparent">
                  Get answers you can verify.
                </span>
              </h1>
              <p className="mt-5 max-w-xl text-base leading-7 text-muted-foreground sm:text-lg">
                DocMind AI turns a folder of reports, contracts and spreadsheets into a
                searchable knowledge workspace. Every answer streams with citation links back
                to the exact page and passage.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link
                  href="/register"
                  className="inline-flex h-12 items-center gap-2 rounded-xl bg-primary px-6 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition hover:bg-indigo-700"
                >
                  Create your workspace <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/login"
                  className="inline-flex h-12 items-center gap-2 rounded-xl border border-border bg-card px-6 text-sm font-semibold text-foreground shadow-sm hover:bg-accent"
                >
                  Sign in to an existing workspace
                </Link>
              </div>
              <p className="mt-4 text-xs text-muted-foreground">
                No credit card required. Your first personal workspace is created automatically.
              </p>
            </div>

            <div className="relative animate-fade-up [animation-delay:120ms]">
              <div className="absolute -inset-6 rounded-[2rem] bg-gradient-to-br from-indigo-200/50 via-sky-100/60 to-transparent blur-2xl" />
              <div className="relative overflow-hidden rounded-2xl border border-white/70 bg-card shadow-2xl shadow-indigo-900/10">
                <div className="flex items-center gap-2 border-b border-border bg-slate-50/80 px-4 py-3">
                  <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
                  <span className="ml-3 text-xs font-medium text-muted-foreground">
                    Q3 Financial Report · conversation
                  </span>
                </div>
                <div className="space-y-4 p-5">
                  <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm text-white">
                    What changed in operating margin this quarter, and which page supports it?
                  </div>
                  <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-border bg-slate-50 px-4 py-3 text-sm">
                    <p className="text-foreground">
                      Operating margin expanded to 18.4% from 16.1%, driven by lower cloud
                      infrastructure spend and a shift toward annual contracts
                      <span className="mx-1 inline-flex rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-semibold text-indigo-700 ring-1 ring-indigo-100">
                        Q3 Report — Page 4
                      </span>
                      .
                    </p>
                    <div className="mt-3 flex items-center gap-2 text-[11px] text-muted-foreground">
                      <BadgeCheck className="h-3.5 w-3.5 text-emerald-600" />
                      Citation validated · 3 sources retrieved · reranked
                    </div>
                  </div>
                  <div className="rounded-xl border border-border bg-card p-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      Retrieved context
                    </p>
                    <div className="mt-2 space-y-2">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="grid h-6 w-6 place-items-center rounded-md bg-indigo-50 text-[10px] font-bold text-indigo-700">01</span>
                        <span className="flex-1 truncate">Q3_Financial_Report.pdf · page 4</span>
                        <span className="font-mono text-[10px] text-emerald-600">0.94</span>
                      </div>
                      <div className="flex items-center gap-2 text-xs">
                        <span className="grid h-6 w-6 place-items-center rounded-md bg-slate-100 text-[10px] font-bold text-slate-600">02</span>
                        <span className="flex-1 truncate">Q3_Financial_Report.pdf · page 5</span>
                        <span className="font-mono text-[10px] text-emerald-600">0.71</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="capabilities" className="border-y border-border/70 bg-white/60 px-5 py-20">
          <div className="mx-auto max-w-6xl">
            <div className="max-w-2xl">
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-indigo-600">Built for verification</p>
              <h2 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
                Retrieval quality you can inspect
              </h2>
              <p className="mt-3 text-muted-foreground">
                DocMind exposes the retrieval pipeline instead of hiding it: candidate counts,
                reranker choice, embedding backend and citation scores are available in the API
                and the interface.
              </p>
            </div>
            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {capabilities.map((item) => (
                <div
                  key={item.title}
                  className="group rounded-2xl border border-border bg-card p-5 shadow-sm transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md"
                >
                  <span className="grid h-10 w-10 place-items-center rounded-xl bg-indigo-50 text-indigo-600 group-hover:bg-indigo-100">
                    <item.icon className="h-5 w-5" />
                  </span>
                  <h3 className="mt-4 font-semibold">{item.title}</h3>
                  <p className="mt-1.5 text-sm leading-6 text-muted-foreground">{item.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="workflow" className="px-5 py-20">
          <div className="mx-auto max-w-6xl">
            <div className="text-center">
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-indigo-600">The core loop</p>
              <h2 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
                From upload to verified answer
              </h2>
            </div>
            <div className="mt-12 grid gap-6 md:grid-cols-4">
              {workflow.map((step, index) => (
                <div key={step.title} className="relative">
                  {index < workflow.length - 1 ? (
                    <div className="absolute left-12 top-6 hidden h-px w-[calc(100%-2rem)] bg-gradient-to-r from-indigo-200 to-transparent md:block" />
                  ) : null}
                  <div className="relative flex flex-col items-start">
                    <span className="grid h-12 w-12 place-items-center rounded-2xl border border-indigo-100 bg-card text-indigo-600 shadow-sm">
                      <step.icon className="h-5 w-5" />
                    </span>
                    <p className="mt-4 text-[11px] font-bold uppercase tracking-[0.18em] text-muted-foreground">
                      Step {index + 1}
                    </p>
                    <h3 className="mt-1 font-semibold">{step.title}</h3>
                    <p className="mt-1.5 text-sm leading-6 text-muted-foreground">{step.body}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="security" className="px-5 pb-20">
          <div className="mx-auto grid max-w-6xl gap-10 rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-600 to-indigo-800 p-8 text-white shadow-xl shadow-indigo-900/20 sm:p-12 lg:grid-cols-[1.1fr_0.9fr]">
            <div>
              <span className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold ring-1 ring-inset ring-white/20">
                <LockKeyhole className="h-3.5 w-3.5" /> Security by default
              </span>
              <h2 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">
                Tenant isolation is enforced in every query
              </h2>
              <p className="mt-4 max-w-xl text-sm leading-7 text-indigo-100">
                Access tokens live in memory. Refresh tokens rotate in HttpOnly cookies scoped
                to the auth path. Every retrieval, document, conversation and studio request
                checks workspace membership before touching data.
              </p>
              <div className="mt-6 grid gap-3 text-sm text-indigo-50 sm:grid-cols-2">
                {[
                  "Argon2 password hashing",
                  "Rotating refresh sessions",
                  "Role-based access control",
                  "Cross-tenant 404 responses",
                  "Prompt-injection heuristics",
                  "Audit logging and rate limits",
                ].map((item) => (
                  <div key={item} className="flex items-center gap-2">
                    <BadgeCheck className="h-4 w-4 text-emerald-300" />
                    {item}
                  </div>
                ))}
              </div>
            </div>
            <div className="rounded-2xl border border-white/15 bg-white/10 p-5 backdrop-blur">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-200">
                Grounding contract
              </p>
              <ol className="mt-4 space-y-4 text-sm text-indigo-50">
                <li className="flex gap-3">
                  <span className="font-mono text-xs text-indigo-300">01</span>
                  Retrieve only chunks inside the selected workspace and document scope.
                </li>
                <li className="flex gap-3">
                  <span className="font-mono text-xs text-indigo-300">02</span>
                  Refuse when the reranked evidence does not clear the relevance threshold.
                </li>
                <li className="flex gap-3">
                  <span className="font-mono text-xs text-indigo-300">03</span>
                  Validate every citation marker against the retrieved set before persisting.
                </li>
                <li className="flex gap-3">
                  <span className="font-mono text-xs text-indigo-300">04</span>
                  Store the answer, citations, retrieval metadata and token usage together.
                </li>
              </ol>
            </div>
          </div>
        </section>

        <section className="border-t border-border/70 bg-white/70 px-5 py-16">
          <div className="mx-auto flex max-w-4xl flex-col items-center text-center">
            <Logo />
            <h2 className="mt-6 text-3xl font-bold tracking-tight">Bring your first document.</h2>
            <p className="mt-2 max-w-xl text-muted-foreground">
              Create a workspace, upload a real PDF, and follow the answer back to its source.
            </p>
            <Link
              href="/register"
              className="mt-6 inline-flex h-12 items-center gap-2 rounded-xl bg-primary px-6 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 hover:bg-indigo-700"
            >
              Get started <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border/70 px-5 py-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 text-xs text-muted-foreground sm:flex-row">
          <span>DocMind AI 2.0 · document intelligence workspace</span>
          <span className="flex items-center gap-4">
            <Link href="/login" className="hover:text-foreground">Sign in</Link>
            <Link href="/register" className="hover:text-foreground">Create account</Link>
            <a href="/api/docs" className="hover:text-foreground">API docs</a>
          </span>
        </div>
      </footer>
    </div>
  );
}
