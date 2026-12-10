"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  Clock,
  Download,
  FileText,
  Hash,
  Layers,
  RefreshCw,
  Tag,
  Trash2,
  Wrench,
} from "lucide-react";
import { api, ApiError, downloadDocument, fetchDocumentBlob, formatBytes } from "@/lib/api";
import type { Chunk, Conversation, Document, Job } from "@/lib/types";
import { PageHeader } from "@/components/page-header";
import { PdfViewer } from "@/components/pdf-viewer";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { formatDate, relativeTime } from "@/lib/utils";

function ImagePreview({ documentId }: { documentId: string }) {
  const [url, setUrl] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    (async () => {
      try {
        const blob = await fetchDocumentBlob(documentId);
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      } catch (caught) {
        if (!cancelled) setError(caught instanceof Error ? caught.message : "Preview failed.");
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId]);

  if (error) return <p className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>;
  if (!url) return <Skeleton className="h-64" />;
  return (
    <img src={url} alt="Document preview" className="max-h-[70vh] w-auto rounded-xl border border-border bg-white object-contain" />
  );
}

export default function DocumentDetailPage() {
  const params = useParams<{ id: string }>();
  const documentId = params.id;
  const router = useRouter();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [tab, setTab] = React.useState("preview");
  const [deleteOpen, setDeleteOpen] = React.useState(false);
  const [tagOpen, setTagOpen] = React.useState(false);
  const [tagValue, setTagValue] = React.useState("");

  const documentQuery = useQuery({
    queryKey: ["document", documentId],
    queryFn: () => api<Document>(`/documents/${documentId}`),
    enabled: Boolean(documentId),
    refetchInterval: (state) => {
      const data = state.state.data as Document | undefined;
      return data && ["uploaded", "queued", "processing"].includes(data.status) ? 2500 : false;
    },
  });

  const chunksQuery = useQuery({
    queryKey: ["document-chunks", documentId],
    queryFn: () => api<Chunk[]>(`/documents/${documentId}/chunks`),
    enabled: Boolean(documentId) && tab === "chunks",
  });

  const jobsQuery = useQuery({
    queryKey: ["document-jobs", documentId],
    queryFn: () => api<Job[]>(`/documents/${documentId}/jobs`),
    enabled: Boolean(documentId) && (tab === "jobs" || documentQuery.data?.status === "failed"),
  });

  const suggestionsQuery = useQuery({
    queryKey: ["document-suggestions", documentId],
    queryFn: () => api<string[]>(`/documents/${documentId}/suggested-questions`),
    enabled: Boolean(documentId) && tab === "questions",
  });

  const retry = useMutation({
    mutationFn: () => api<Job>(`/documents/${documentId}/retry`, { method: "POST" }),
    onSuccess: () => {
      toast({ title: "Re-index queued", description: "The document will be processed again.", variant: "success" });
      void queryClient.invalidateQueries({ queryKey: ["document", documentId] });
      void queryClient.invalidateQueries({ queryKey: ["document-jobs", documentId] });
    },
    onError: (error) =>
      toast({
        title: "Retry failed",
        description: error instanceof ApiError ? error.message : "Could not queue the job.",
        variant: "error",
      }),
  });

  const updateTags = useMutation({
    mutationFn: (tags: string[]) => api<Document>(`/documents/${documentId}`, { method: "PATCH", body: { tags } }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["document", documentId], updated);
      setTagOpen(false);
      toast({ title: "Tags updated", variant: "success" });
    },
    onError: (error) =>
      toast({
        title: "Update failed",
        description: error instanceof ApiError ? error.message : "Tags could not be saved.",
        variant: "error",
      }),
  });

  const remove = useMutation({
    mutationFn: () => api(`/documents/${documentId}`, { method: "DELETE" }),
    onSuccess: () => {
      toast({ title: "Document deleted", variant: "success" });
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      router.replace("/documents");
    },
    onError: (error) =>
      toast({
        title: "Delete failed",
        description: error instanceof ApiError ? error.message : "The document could not be deleted.",
        variant: "error",
      }),
  });

  const startChat = useMutation({
    mutationFn: () =>
      api<Conversation>("/conversations", {
        method: "POST",
        body: {
          workspace_id: documentQuery.data?.workspace_id,
          document_ids: [documentId],
          title: `Questions about ${documentQuery.data?.name ?? "document"}`,
        },
      }),
    onSuccess: (conversation) => router.push(`/chat?c=${conversation.id}`),
    onError: (error) =>
      toast({
        title: "Conversation could not start",
        description: error instanceof ApiError ? error.message : "Try again.",
        variant: "error",
      }),
  });

  if (documentQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  if (documentQuery.isError || !documentQuery.data) {
    return (
      <EmptyState
        icon={<FileText className="h-8 w-8" />}
        title="Document not found"
        description="It may have been deleted, or it belongs to another workspace."
        action={<Link href="/documents"><Button variant="outline"><ArrowLeft className="h-4 w-4" /> Back to library</Button></Link>}
      />
    );
  }

  const document = documentQuery.data;
  const metadata = document.doc_metadata ?? {};
  const tabs = [
    { value: "preview", label: "Source preview" },
    { value: "chunks", label: `Chunks${document.chunk_count ? ` (${document.chunk_count})` : ""}` },
    { value: "questions", label: "Suggested questions" },
    { value: "jobs", label: "Processing jobs" },
  ];

  return (
    <div className="animate-fade-up">
      <div className="mb-3">
        <Link href="/documents" className="inline-flex items-center gap-1 text-xs font-semibold text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Document library
        </Link>
      </div>

      <PageHeader
        title={document.name}
        description={`${document.extension.toUpperCase()} · ${formatBytes(document.size_bytes)} · uploaded ${formatDate(document.created_at, true)}`}
        actions={
          <>
            <Button variant="outline" onClick={() => downloadDocument(document.id, document.original_filename)}>
              <Download className="h-4 w-4" /> Download
            </Button>
            <Button variant="outline" onClick={() => startChat.mutate()} loading={startChat.isPending}>
              <Bot className="h-4 w-4" /> Ask about this
            </Button>
            <Button onClick={() => {
              setTagValue(document.tags.join(", "));
              setTagOpen(true);
            }}>
              <Tag className="h-4 w-4" /> Edit tags
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <StatusBadge status={document.status} />
        {document.has_ocr ? <Badge variant="primary">OCR used</Badge> : null}
        {document.tags.map((tag) => <Badge key={tag} variant="outline">{tag}</Badge>)}
        {document.status === "failed" ? (
          <Button size="sm" variant="outline" onClick={() => retry.mutate()} loading={retry.isPending}>
            <RefreshCw className="h-3.5 w-3.5" /> Retry indexing
          </Button>
        ) : null}
        <Button size="sm" variant="ghost" className="text-red-600 hover:bg-red-50" onClick={() => setDeleteOpen(true)}>
          <Trash2 className="h-3.5 w-3.5" /> Delete
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        <div className="min-w-0 space-y-4">
          <Tabs tabs={tabs} value={tab} onValueChange={setTab} />

          {tab === "preview" ? (
            <Card>
              <CardContent className="p-4">
                {document.extension === "pdf" ? (
                  <PdfViewer documentId={document.id} />
                ) : ["png", "jpg", "jpeg"].includes(document.extension) ? (
                  <ImagePreview documentId={document.id} />
                ) : document.status === "indexed" ? (
                  <div className="rounded-xl border border-dashed border-border bg-muted/30 p-8 text-center">
                    <FileText className="mx-auto h-9 w-9 text-indigo-400" />
                    <p className="mt-2 text-sm font-medium">Original file available</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      This format is indexed as text. Download the original or inspect the extracted chunks.
                    </p>
                    <Button variant="outline" size="sm" className="mt-3" onClick={() => downloadDocument(document.id, document.original_filename)}>
                      <Download className="h-3.5 w-3.5" /> Download original
                    </Button>
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-border bg-muted/30 p-8 text-center text-sm text-muted-foreground">
                    {document.error_message ?? "Processing has not finished yet. Preview will appear when indexing completes."}
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}

          {tab === "chunks" ? (
            <Card>
              <CardHeader>
                <h2 className="text-sm font-semibold">Extracted chunks</h2>
                <p className="text-xs text-muted-foreground">These are the exact passages retrieval can cite.</p>
              </CardHeader>
              <CardContent className="space-y-3">
                {chunksQuery.isLoading ? (
                  <div className="space-y-2">{Array.from({ length: 3 }).map((_, index) => <Skeleton key={index} className="h-20" />)}</div>
                ) : chunksQuery.data?.length ? (
                  chunksQuery.data.map((chunk) => (
                    <div key={chunk.id} className="rounded-xl border border-border bg-muted/20 p-3">
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                        <span className="font-mono">#{chunk.chunk_index}</span>
                        {chunk.page_number ? <Badge variant="primary">page {chunk.page_number}</Badge> : null}
                        {chunk.section ? <Badge variant="outline">{chunk.section}</Badge> : null}
                        <span className="ml-auto">{chunk.token_count} tokens</span>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{chunk.content}</p>
                    </div>
                  ))
                ) : (
                  <EmptyState icon={<Layers className="h-7 w-7" />} title="No chunks yet" description="Chunks appear after ingestion completes." className="py-8" />
                )}
              </CardContent>
            </Card>
          ) : null}

          {tab === "questions" ? (
            <Card>
              <CardHeader>
                <h2 className="text-sm font-semibold">Suggested questions</h2>
                <p className="text-xs text-muted-foreground">Generated from the indexed content to help you start.</p>
              </CardHeader>
              <CardContent className="space-y-2">
                {suggestionsQuery.isLoading ? (
                  <Skeleton className="h-32" />
                ) : suggestionsQuery.data?.length ? (
                  suggestionsQuery.data.map((question) => (
                    <button
                      key={question}
                      type="button"
                      onClick={() => startChat.mutate()}
                      className="flex w-full items-center justify-between gap-3 rounded-lg border border-border bg-card p-3 text-left text-sm hover:border-indigo-200 hover:bg-indigo-50/40"
                    >
                      <span>{question}</span>
                      <Bot className="h-4 w-4 shrink-0 text-indigo-500" />
                    </button>
                  ))
                ) : (
                  <EmptyState icon={<Bot className="h-7 w-7" />} title="No suggestions available" description="Ask a question in chat to get started." className="py-8" />
                )}
              </CardContent>
            </Card>
          ) : null}

          {tab === "jobs" ? (
            <Card>
              <CardHeader>
                <h2 className="text-sm font-semibold">Processing jobs</h2>
                <p className="text-xs text-muted-foreground">Ingestion attempts with durations and errors.</p>
              </CardHeader>
              <CardContent className="space-y-2">
                {jobsQuery.isLoading ? (
                  <Skeleton className="h-32" />
                ) : jobsQuery.data?.length ? (
                  jobsQuery.data.map((job) => (
                    <div key={job.id} className="rounded-lg border border-border p-3 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={job.status} />
                        <span className="font-medium">{job.job_type}</span>
                        <span className="text-muted-foreground">attempt {job.attempts}</span>
                        {job.duration_ms != null ? <span className="text-muted-foreground">{Math.round(job.duration_ms)} ms</span> : null}
                        <span className="ml-auto text-muted-foreground">{relativeTime(job.created_at)}</span>
                      </div>
                      {job.error ? <p className="mt-2 rounded bg-red-50 p-2 text-red-700">{job.error}</p> : null}
                      {job.log ? <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-2 font-mono text-[10px] text-slate-200">{job.log}</pre> : null}
                    </div>
                  ))
                ) : (
                  <EmptyState icon={<Clock className="h-7 w-7" />} title="No jobs recorded" className="py-8" />
                )}
              </CardContent>
            </Card>
          ) : null}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Indexed facts</h2></CardHeader>
            <CardContent className="space-y-2 text-xs">
              {[
                { label: "Status", value: <StatusBadge status={document.status} /> },
                { label: "Pages", value: document.page_count || "—" },
                { label: "Chunks", value: document.chunk_count || "—" },
                { label: "File size", value: formatBytes(document.size_bytes) },
                { label: "MIME type", value: <span className="font-mono text-[10px]">{document.mime_type}</span> },
                { label: "Checksum", value: <span className="font-mono text-[10px]">{document.checksum_sha256.slice(0, 16)}…</span> },
                { label: "Indexed", value: document.processing_finished_at ? relativeTime(document.processing_finished_at) : "—" },
              ].map((row) => (
                <div key={row.label} className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">{row.label}</span>
                  <span className="text-right font-medium">{row.value}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Parser metadata</h2></CardHeader>
            <CardContent>
              {Object.keys(metadata).length ? (
                <dl className="space-y-1.5 text-xs">
                  {Object.entries(metadata).slice(0, 12).map(([key, value]) => (
                    <div key={key} className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{key.replace(/_/g, " ")}</dt>
                      <dd className="max-w-[150px] truncate text-right font-medium" title={String(value)}>
                        {typeof value === "object" ? JSON.stringify(value) : String(value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="text-xs text-muted-foreground">No extra parser metadata.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Grounding checklist</h2></CardHeader>
            <CardContent className="space-y-2 text-[11px] text-muted-foreground">
              {[
                { ok: document.status === "indexed", label: "Document indexed" },
                { ok: document.chunk_count > 0, label: "Chunks stored with page numbers" },
                { ok: document.page_count > 0 || document.extension !== "pdf", label: "Page-aware parsing" },
                { ok: !document.error_message, label: "No ingestion errors" },
              ].map((item) => (
                <div key={item.label} className="flex items-center gap-2">
                  <CheckCircle2 className={`h-3.5 w-3.5 ${item.ok ? "text-emerald-500" : "text-slate-300"}`} />
                  {item.label}
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>

      <Dialog
        open={tagOpen}
        onOpenChange={setTagOpen}
        title="Edit tags"
        description="Comma-separated tags used for filtering and retrieval scoping."
        footer={
          <>
            <Button variant="ghost" onClick={() => setTagOpen(false)}>Cancel</Button>
            <Button
              loading={updateTags.isPending}
              onClick={() =>
                updateTags.mutate(
                  Array.from(
                    new Set(
                      tagValue
                        .split(",")
                        .map((tag) => tag.trim())
                        .filter(Boolean),
                    ),
                  ).slice(0, 20),
                )
              }
            >
              Save tags
            </Button>
          </>
        }
      >
        <Input value={tagValue} onChange={(event) => setTagValue(event.target.value)} placeholder="finance, contract, q3" />
        <div className="mt-3 flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
          <Hash className="h-3.5 w-3.5" /> {tagValue.split(",").map((tag) => tag.trim()).filter(Boolean).length} tags
        </div>
      </Dialog>

      <Dialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete this document?"
        description="Chunks, vectors, jobs and citations tied to this document will be removed. This cannot be undone."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>Cancel</Button>
            <Button variant="destructive" loading={remove.isPending} onClick={() => remove.mutate()}>
              <Trash2 className="h-4 w-4" /> Delete document
            </Button>
          </>
        }
      >
        <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
          <p className="font-medium">{document.name}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">{document.chunk_count} chunks · {formatBytes(document.size_bytes)}</p>
        </div>
      </Dialog>
    </div>
  );
}
