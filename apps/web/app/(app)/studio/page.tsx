"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeftRight,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  FileQuestion,
  Layers,
  Lightbulb,
  Loader2,
  RefreshCw,
  Sparkles,
  Wand2,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type {
  Comparison,
  Document,
  Extraction,
  Flashcard,
  Page,
  Quiz,
  Summary,
} from "@/lib/types";
import { useWorkspace } from "@/components/providers";
import { PageHeader } from "@/components/page-header";
import { MarkdownText } from "@/components/markdown-text";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Tabs } from "@/components/ui/tabs";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { cn, titleCase } from "@/lib/utils";

const SUMMARY_KINDS = [
  { value: "short", label: "Short summary" },
  { value: "detailed", label: "Detailed summary" },
  { value: "executive", label: "Executive brief" },
  { value: "key_points", label: "Key points" },
  { value: "action_items", label: "Action items" },
  { value: "section_wise", label: "Section by section" },
];

const EXTRACTION_SCHEMAS = [
  { value: "contacts", label: "Contacts" },
  { value: "dates_amounts", label: "Dates & amounts" },
  { value: "contract_clauses", label: "Contract clauses" },
  { value: "invoice", label: "Invoice fields" },
  { value: "custom", label: "Custom fields" },
];

function ProviderLine({ provider, model, createdAt }: { provider?: string; model?: string; createdAt?: string }) {
  if (!provider) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
      <Badge variant="primary">{provider}</Badge>
      {model ? <span className="font-mono">{model}</span> : null}
      {createdAt ? <span>generated {new Date(createdAt).toLocaleString()}</span> : null}
    </div>
  );
}

function SummaryPanel({ documentId }: { documentId: string }) {
  const { toast } = useToast();
  const [kind, setKind] = React.useState("executive");
  const [forceRefresh, setForceRefresh] = React.useState(false);
  const summary = useMutation({
    mutationFn: () =>
      api<Summary>("/summaries", {
        method: "POST",
        body: { document_id: documentId, kind, force_refresh: forceRefresh },
      }),
    onError: (error) =>
      toast({
        title: "Summary failed",
        description: error instanceof ApiError ? error.message : "The provider did not return a summary.",
        variant: "error",
      }),
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <h2 className="text-sm font-semibold">Summary settings</h2>
          <p className="text-xs text-muted-foreground">Choose the audience and depth.</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Kind</label>
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              {SUMMARY_KINDS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </Select>
          </div>
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            <input type="checkbox" checked={forceRefresh} onChange={(event) => setForceRefresh(event.target.checked)} className="h-4 w-4 rounded border-border" />
            Regenerate even if a cached summary exists
          </label>
          <Button className="w-full" loading={summary.isPending} onClick={() => summary.mutate()} disabled={!documentId}>
            <Wand2 className="h-4 w-4" /> Generate summary
          </Button>
          <p className="text-[11px] leading-5 text-muted-foreground">
            Summaries are grounded in the indexed chunks of the document. The provider name is stored alongside the output.
          </p>
        </CardContent>
      </Card>

      <Card className="min-h-[320px]">
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold">Result</h2>
            <p className="text-xs text-muted-foreground">Executive-quality brief with source-aware content.</p>
          </div>
          {summary.data ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : null}
        </CardHeader>
        <CardContent>
          {summary.isPending ? (
            <div className="flex h-56 flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-6 w-6 animate-spin text-indigo-500" /> Reading the document…
            </div>
          ) : summary.data ? (
            <div>
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <Badge variant="outline">{titleCase(summary.data.kind)}</Badge>
                <ProviderLine provider={summary.data.provider} model={summary.data.model} createdAt={summary.data.created_at} />
              </div>
              <MarkdownText content={summary.data.content} />
            </div>
          ) : (
            <EmptyState icon={<Sparkles className="h-8 w-8" />} title="No summary yet" description="Pick a kind and generate a summary for this document." className="border-0" />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function ComparePanel({ documents }: { documents: Document[] }) {
  const { toast } = useToast();
  const [selected, setSelected] = React.useState<string[]>([]);
  const [focus, setFocus] = React.useState("pricing, obligations and renewal terms");

  React.useEffect(() => {
    if (!selected.length && documents.length >= 2) {
      setSelected(documents.slice(0, 2).map((item) => item.id));
    }
  }, [documents, selected.length]);

  const compare = useMutation({
    mutationFn: () =>
      api<Comparison>("/comparisons", {
        method: "POST",
        body: { document_ids: selected, focus: focus.trim() || null },
      }),
    onError: (error) =>
      toast({
        title: "Comparison failed",
        description: error instanceof ApiError ? error.message : "The provider did not return a comparison.",
        variant: "error",
      }),
  });

  const toggle = (id: string) => {
    setSelected((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (current.length >= 6) return current;
      return [...current, id];
    });
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <h2 className="text-sm font-semibold">Comparison settings</h2>
          <p className="text-xs text-muted-foreground">Select 2–6 indexed documents.</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="max-h-52 space-y-1 overflow-y-auto rounded-lg border border-border p-2 scrollbar-thin">
            {documents.length ? documents.map((document) => (
              <label key={document.id} className="flex cursor-pointer items-center gap-2 rounded-md p-1.5 text-xs hover:bg-muted">
                <input
                  type="checkbox"
                  checked={selected.includes(document.id)}
                  onChange={() => toggle(document.id)}
                  className="h-4 w-4 rounded border-border"
                />
                <span className="min-w-0 flex-1 truncate">{document.name}</span>
              </label>
            )) : <p className="p-2 text-center text-xs text-muted-foreground">No indexed documents.</p>}
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Focus</label>
            <Textarea value={focus} onChange={(event) => setFocus(event.target.value)} rows={3} className="min-h-16 text-xs" />
          </div>
          <Button className="w-full" loading={compare.isPending} disabled={selected.length < 2} onClick={() => compare.mutate()}>
            <ArrowLeftRight className="h-4 w-4" /> Compare documents
          </Button>
        </CardContent>
      </Card>

      <Card className="min-h-[320px]">
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold">Comparison</h2>
            <p className="text-xs text-muted-foreground">Aligned findings across the selected documents.</p>
          </div>
          {compare.data ? <Badge variant="outline">{compare.data.document_ids.length} documents</Badge> : null}
        </CardHeader>
        <CardContent>
          {compare.isPending ? (
            <div className="flex h-56 flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-6 w-6 animate-spin text-indigo-500" /> Reading all documents…
            </div>
          ) : compare.data ? (
            <div>
              <div className="mb-3"><ProviderLine provider={compare.data.provider} model={compare.data.model} createdAt={compare.data.created_at} /></div>
              <MarkdownText content={compare.data.content} />
            </div>
          ) : (
            <EmptyState icon={<ArrowLeftRight className="h-8 w-8" />} title="Nothing compared yet" description="Select at least two documents and run a comparison." className="border-0" />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function QuizPanel({ documentId }: { documentId: string }) {
  const { toast } = useToast();
  const [count, setCount] = React.useState(5);
  const [difficulty, setDifficulty] = React.useState("medium");
  const [types, setTypes] = React.useState<string[]>(["multiple_choice", "true_false", "short_answer"]);
  const [revealed, setRevealed] = React.useState<Set<number>>(new Set());

  const quiz = useMutation({
    mutationFn: () =>
      api<Quiz>("/studio/quizzes", {
        method: "POST",
        body: { document_id: documentId, num_questions: count, difficulty, types },
      }),
    onSuccess: () => setRevealed(new Set()),
    onError: (error) =>
      toast({
        title: "Quiz failed",
        description: error instanceof ApiError ? error.message : "The quiz could not be generated.",
        variant: "error",
      }),
  });

  const toggleType = (value: string) => {
    setTypes((current) =>
      current.includes(value) ? current.filter((item) => item !== value) : [...current, value],
    );
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <h2 className="text-sm font-semibold">Quiz settings</h2>
          <p className="text-xs text-muted-foreground">Assess recall against the document.</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Questions</label>
            <Select value={String(count)} onChange={(event) => setCount(Number(event.target.value))}>
              {[3, 5, 8, 10, 15, 20].map((value) => <option key={value} value={value}>{value} questions</option>)}
            </Select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Difficulty</label>
            <Select value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
              {["easy", "medium", "hard"].map((value) => <option key={value} value={value}>{titleCase(value)}</option>)}
            </Select>
          </div>
          <div>
            <p className="mb-1.5 text-xs font-semibold text-muted-foreground">Question types</p>
            <div className="space-y-1">
              {["multiple_choice", "true_false", "short_answer"].map((value) => (
                <label key={value} className="flex items-center gap-2 text-xs text-muted-foreground">
                  <input type="checkbox" checked={types.includes(value)} onChange={() => toggleType(value)} className="h-4 w-4 rounded border-border" />
                  {titleCase(value)}
                </label>
              ))}
            </div>
          </div>
          <Button className="w-full" loading={quiz.isPending} disabled={!documentId || !types.length} onClick={() => quiz.mutate()}>
            <FileQuestion className="h-4 w-4" /> Generate quiz
          </Button>
        </CardContent>
      </Card>

      <div className="space-y-3">
        {quiz.isPending ? (
          <Card><CardContent className="flex h-56 items-center justify-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-6 w-6 animate-spin text-indigo-500" /> Building questions…</CardContent></Card>
        ) : quiz.data ? (
          <>
            <div className="flex items-center justify-between">
              <ProviderLine provider={quiz.data.provider} model={quiz.data.model} createdAt={quiz.data.created_at} />
              <Badge variant="outline">{quiz.data.items.length} questions</Badge>
            </div>
            {quiz.data.items.map((item, index) => (
              <Card key={item.id ?? index}>
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 text-[10px] uppercase tracking-wide text-muted-foreground">
                      <span className="grid h-5 w-5 place-items-center rounded bg-indigo-50 text-[10px] font-bold text-indigo-700">{index + 1}</span>
                      {titleCase(item.type)}
                    </div>
                    <button
                      type="button"
                      onClick={() => setRevealed((current) => {
                        const next = new Set(current);
                        if (next.has(index)) next.delete(index); else next.add(index);
                        return next;
                      })}
                      className="text-[11px] font-semibold text-primary hover:underline"
                    >
                      {revealed.has(index) ? "Hide answer" : "Show answer"}
                    </button>
                  </div>
                  <p className="mt-2 text-sm font-medium">{item.question}</p>
                  {item.options.length ? (
                    <ul className="mt-2 space-y-1">
                      {item.options.map((option, optionIndex) => (
                        <li key={optionIndex} className="rounded-md border border-border px-2 py-1 text-xs text-muted-foreground">
                          <span className="mr-1 font-semibold text-slate-500">{String.fromCharCode(65 + optionIndex)}.</span>{option}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {revealed.has(index) ? (
                    <div className="mt-2 rounded-lg bg-emerald-50 p-2 text-xs text-emerald-800">
                      <p><span className="font-semibold">Answer:</span> {item.answer}</p>
                      {item.explanation ? <p className="mt-1 text-emerald-700">{item.explanation}</p> : null}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </>
        ) : (
          <Card><CardContent><EmptyState icon={<FileQuestion className="h-8 w-8" />} title="No quiz yet" description="Configure the quiz and generate a set of questions." className="border-0" /></CardContent></Card>
        )}
      </div>
    </div>
  );
}

function FlashcardsPanel({ documentId }: { documentId: string }) {
  const { toast } = useToast();
  const [count, setCount] = React.useState(10);
  const [flipped, setFlipped] = React.useState<Set<number>>(new Set());
  const cards = useMutation({
    mutationFn: () =>
      api<Flashcard>("/studio/flashcards", { method: "POST", body: { document_id: documentId, num_cards: count } }),
    onSuccess: () => setFlipped(new Set()),
    onError: (error) =>
      toast({
        title: "Flashcards failed",
        description: error instanceof ApiError ? error.message : "Cards could not be generated.",
        variant: "error",
      }),
  });

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-col items-end gap-3 p-4 sm:flex-row sm:items-end">
          <div className="w-full sm:w-48">
            <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Cards</label>
            <Select value={String(count)} onChange={(event) => setCount(Number(event.target.value))}>
              {[3, 5, 8, 10, 15, 20, 30].map((value) => <option key={value} value={value}>{value} cards</option>)}
            </Select>
          </div>
          <Button loading={cards.isPending} disabled={!documentId} onClick={() => cards.mutate()}>
            <Layers className="h-4 w-4" /> Generate flashcards
          </Button>
          <p className="mr-auto text-[11px] text-muted-foreground sm:order-first">
            Click a card to reveal the definition, then generate another set for more coverage.
          </p>
        </CardContent>
      </Card>

      {cards.isPending ? (
        <Card><CardContent className="flex h-48 items-center justify-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-6 w-6 animate-spin text-indigo-500" /> Creating cards…</CardContent></Card>
      ) : cards.data ? (
        <>
          <ProviderLine provider={cards.data.provider} model={cards.data.model} createdAt={cards.data.created_at} />
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {cards.data.items.map((item, index) => {
              const front = (item.front ?? item.term ?? `Card ${index + 1}`) as string;
              const back = (item.back ?? item.definition ?? "") as string;
              const isFlipped = flipped.has(index);
              return (
                <button
                  key={index}
                  type="button"
                  onClick={() => setFlipped((current) => {
                    const next = new Set(current);
                    if (next.has(index)) next.delete(index); else next.add(index);
                    return next;
                  })}
                  className={cn(
                    "min-h-40 rounded-xl border p-4 text-left shadow-sm transition-all",
                    isFlipped ? "border-indigo-200 bg-indigo-50/60" : "border-border bg-card hover:border-indigo-200",
                  )}
                >
                  <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    <span>Card {index + 1}</span>
                    <span>{isFlipped ? "Definition" : "Term"}</span>
                  </div>
                  <p className={cn("mt-3 text-sm leading-6", isFlipped ? "text-slate-700" : "font-semibold")}>
                    {isFlipped ? back : front}
                  </p>
                  <p className="mt-3 text-[10px] text-indigo-500">{isFlipped ? "Click to show term" : "Click to reveal"}</p>
                </button>
              );
            })}
          </div>
        </>
      ) : (
        <Card><CardContent><EmptyState icon={<Layers className="h-8 w-8" />} title="No flashcards yet" description="Generate a deck from the document to study key terms." className="border-0" /></CardContent></Card>
      )}
    </div>
  );
}

function ExtractionPanel({ documentId }: { documentId: string }) {
  const { toast } = useToast();
  const [schema, setSchema] = React.useState("dates_amounts");
  const [customFields, setCustomFields] = React.useState("");
  const extraction = useMutation({
    mutationFn: () =>
      api<Extraction>("/studio/extractions", {
        method: "POST",
        body: {
          document_id: documentId,
          schema_name: schema,
          custom_fields: customFields.split(",").map((item) => item.trim()).filter(Boolean),
        },
      }),
    onError: (error) =>
      toast({
        title: "Extraction failed",
        description: error instanceof ApiError ? error.message : "The schema could not be extracted.",
        variant: "error",
      }),
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <h2 className="text-sm font-semibold">Extraction schema</h2>
          <p className="text-xs text-muted-foreground">Pull structured fields out of the document.</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <Select value={schema} onChange={(event) => setSchema(event.target.value)}>
            {EXTRACTION_SCHEMAS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </Select>
          {schema === "custom" ? (
            <Input value={customFields} onChange={(event) => setCustomFields(event.target.value)} placeholder="effective date, notice period, governing law" />
          ) : null}
          <Button className="w-full" loading={extraction.isPending} disabled={!documentId} onClick={() => extraction.mutate()}>
            <ClipboardList className="h-4 w-4" /> Extract fields
          </Button>
          <p className="text-[11px] leading-5 text-muted-foreground">
            Deterministic fallbacks run when no generative model is configured, so the schema always returns something inspectable.
          </p>
        </CardContent>
      </Card>

      <Card className="min-h-[300px]">
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold">Extracted data</h2>
            <p className="text-xs text-muted-foreground">Field values with source references where available.</p>
          </div>
          {extraction.data ? <Badge variant="outline">{extraction.data.schema_name}</Badge> : null}
        </CardHeader>
        <CardContent>
          {extraction.isPending ? (
            <div className="flex h-48 items-center justify-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-5 w-5 animate-spin text-indigo-500" /> Extracting…</div>
          ) : extraction.data ? (
            <div>
              <div className="mb-3"><ProviderLine provider={extraction.data.provider} model={extraction.data.model} createdAt={extraction.data.created_at} /></div>
              <div className="grid gap-2 sm:grid-cols-2">
                {Object.entries(extraction.data.data).map(([key, value]) => (
                  <div key={key} className="rounded-lg border border-border bg-muted/20 p-3">
                    <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground">{key.replace(/_/g, " ")}</p>
                    {Array.isArray(value) ? (
                      value.length ? (
                        <ul className="mt-1 space-y-1 text-xs text-slate-700">
                          {value.map((item, index) => (
                            <li key={index} className="break-words">{typeof item === "object" ? JSON.stringify(item) : String(item)}</li>
                          ))}
                        </ul>
                      ) : <p className="mt-1 text-xs text-muted-foreground">None found</p>
                    ) : (
                      <p className="mt-1 break-words text-xs font-medium text-slate-700">
                        {value == null || value === "" ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value)}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <EmptyState icon={<ClipboardList className="h-8 w-8" />} title="No fields extracted" description="Pick a schema to pull contacts, dates, amounts or clauses." className="border-0" />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function StudioPage() {
  const { workspaceId } = useWorkspace();
  const [tab, setTab] = React.useState("summary");
  const [documentId, setDocumentId] = React.useState("");

  const documentsQuery = useQuery({
    queryKey: ["studio-documents", workspaceId],
    queryFn: () => api<Page<Document>>(`/documents?workspace_id=${workspaceId}&page_size=100&status=indexed`),
    enabled: Boolean(workspaceId),
  });

  React.useEffect(() => {
    if (!documentId && documentsQuery.data?.items.length) {
      setDocumentId(documentsQuery.data.items[0]?.id ?? "");
    }
  }, [documentsQuery.data, documentId]);

  const documents = documentsQuery.data?.items ?? [];
  const selected = documents.find((item) => item.id === documentId);

  const tabs = [
    { value: "summary", label: "Summary", icon: <Sparkles className="h-3.5 w-3.5" /> },
    { value: "compare", label: "Compare", icon: <ArrowLeftRight className="h-3.5 w-3.5" /> },
    { value: "quiz", label: "Quiz", icon: <FileQuestion className="h-3.5 w-3.5" /> },
    { value: "flashcards", label: "Flashcards", icon: <Layers className="h-3.5 w-3.5" /> },
    { value: "extract", label: "Extract", icon: <ClipboardList className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="animate-fade-up">
      <PageHeader
        title="AI Studio"
        description="Turn indexed documents into summaries, comparisons, study material and structured data. Every tool uses the same retrieval and provider layer as chat."
        actions={
          <div className="flex items-center gap-2">
            <Select
              value={documentId}
              onChange={(event) => setDocumentId(event.target.value)}
              className="h-10 max-w-[280px] text-xs"
              aria-label="Select document"
              disabled={!documents.length}
            >
              {documents.length ? documents.map((document) => (
                <option key={document.id} value={document.id}>{document.name}</option>
              )) : <option value="">No indexed documents</option>}
            </Select>
            <Button variant="outline" size="icon" onClick={() => documentsQuery.refetch()} aria-label="Refresh documents">
              <RefreshCw className={cn("h-4 w-4", documentsQuery.isFetching && "animate-spin")} />
            </Button>
          </div>
        }
      />

      {selected ? (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card px-3 py-2 text-xs">
          <FileQuestion className="h-3.5 w-3.5 text-indigo-500" />
          <span className="font-medium">{selected.name}</span>
          <StatusBadge status={selected.status} />
          <span className="text-muted-foreground">{selected.page_count} pages · {selected.chunk_count} chunks</span>
          <ChevronRight className="ml-auto h-3.5 w-3.5 text-muted-foreground" />
          <span className="text-muted-foreground">Select another document to switch context</span>
        </div>
      ) : null}

      <Tabs tabs={tabs} value={tab} onValueChange={setTab} className="mb-4" />

      {documentsQuery.isLoading ? (
        <div className="grid gap-4 lg:grid-cols-[300px_1fr]"><Skeleton className="h-72" /><Skeleton className="h-72" /></div>
      ) : !documents.length ? (
        <EmptyState
          icon={<Lightbulb className="h-9 w-9 text-indigo-500" />}
          title="No indexed documents yet"
          description="Upload and index a document first. AI Studio only operates on documents that have completed ingestion."
          className="py-16"
        />
      ) : tab === "summary" ? (
        <SummaryPanel documentId={documentId} />
      ) : tab === "compare" ? (
        <ComparePanel documents={documents} />
      ) : tab === "quiz" ? (
        <QuizPanel documentId={documentId} />
      ) : tab === "flashcards" ? (
        <FlashcardsPanel documentId={documentId} />
      ) : (
        <ExtractionPanel documentId={documentId} />
      )}
    </div>
  );
}
