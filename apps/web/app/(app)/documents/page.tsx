"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  File,
  FileImage,
  FileSpreadsheet,
  FileText,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { api, ApiError, formatBytes } from "@/lib/api";
import type { Document, DocumentQuota, DocumentUploadResult, Page } from "@/lib/types";
import { useAuth, useWorkspace } from "@/components/providers";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { cn, formatDate, relativeTime, truncate } from "@/lib/utils";

const STATUS_OPTIONS = ["", "indexed", "processing", "pending", "uploading", "failed"];

function iconFor(extension: string) {
  const value = extension.toLowerCase();
  if (["png", "jpg", "jpeg"].includes(value)) return <FileImage className="h-4 w-4" />;
  if (["csv", "xlsx", "xls"].includes(value)) return <FileSpreadsheet className="h-4 w-4" />;
  if (value === "pdf") return <FileText className="h-4 w-4" />;
  return <File className="h-4 w-4" />;
}

export default function DocumentsPage() {
  const { workspaceId, workspace } = useWorkspace();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [search, setSearch] = React.useState("");
  const deferredSearch = React.useDeferredValue(search);
  const [status, setStatus] = React.useState("");
  const [page, setPage] = React.useState(1);
  const [uploadOpen, setUploadOpen] = React.useState(false);
  const [pendingDelete, setPendingDelete] = React.useState<Document | null>(null);
  const [files, setFiles] = React.useState<File[]>([]);
  const [tags, setTags] = React.useState("");
  const [dragging, setDragging] = React.useState(false);
  const fileInput = React.useRef<HTMLInputElement>(null);

  const query = useQuery({
    queryKey: ["documents", workspaceId, deferredSearch, status, page],
    queryFn: () => {
      const params = new URLSearchParams({
        workspace_id: workspaceId ?? "",
        page: String(page),
        page_size: "20",
        sort: "created_at",
        order: "desc",
      });
      if (deferredSearch.trim()) params.set("search", deferredSearch.trim());
      if (status) params.set("status", status);
      return api<Page<Document>>(`/documents?${params.toString()}`);
    },
    enabled: Boolean(workspaceId),
    refetchInterval: (queryState) => {
      const data = queryState.state.data as Page<Document> | undefined;
      const active = data?.items.some((item) =>
        ["pending", "uploading", "processing"].includes(item.status),
      );
      return active ? 2500 : false;
    },
  });

  const quota = useQuery({
    queryKey: ["document-quota", user?.id],
    queryFn: () => api<DocumentQuota>("/documents/quota"),
    enabled: Boolean(user?.id),
  });
  const limits = quota.data;

  const upload = useMutation({
    mutationFn: async () => {
      if (!workspaceId) throw new Error("Select a workspace first.");
      const form = new FormData();
      form.append("workspace_id", workspaceId);
      form.append("tags", tags);
      for (const file of files) form.append("files", file);
      return api<DocumentUploadResult[]>("/documents/upload", { method: "POST", body: form });
    },
    onSuccess: (results) => {
      const duplicates = results.filter((item) => item.duplicate).length;
      toast({
        title: results.length === 1 ? "Document uploaded" : `${results.length} documents uploaded`,
        description: duplicates
          ? `${duplicates} duplicate file${duplicates > 1 ? "s" : ""} matched an existing checksum and reused the indexed copy.`
          : "Ingestion has started. This page refreshes while processing.",
        variant: "success",
      });
      setFiles([]);
      setTags("");
      setUploadOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["document-quota"] });
    },
    onError: (error) => {
      toast({
        title: "Upload failed",
        description: error instanceof ApiError ? error.message : "The file could not be uploaded.",
        variant: "error",
      });
      // A multi-file request may have saved earlier files before reaching a quota.
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["document-quota"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const remove = useMutation({
    mutationFn: (documentId: string) => api(`/documents/${documentId}`, { method: "DELETE" }),
    onSuccess: () => {
      toast({ title: "Document deleted", description: "Chunks, vectors and jobs were removed.", variant: "success" });
      setPendingDelete(null);
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["document-quota"] });
    },
    onError: (error) => {
      toast({
        title: "Delete failed",
        description: error instanceof ApiError ? error.message : "The document could not be deleted.",
        variant: "error",
      });
    },
  });

  const addFiles = (incoming: FileList | File[]) => {
    const selected = Array.from(incoming).filter((file) => file.size > 0);
    const next = selected.filter((file) => !limits || file.size <= limits.max_file_bytes);
    if (next.length !== selected.length) {
      toast({
        title: "File too large",
        description: `Each document must be at most ${formatBytes(limits!.max_file_bytes)}.`,
        variant: "error",
      });
    }
    setFiles((current) => [...current, ...next].slice(0, 20));
  };

  const totalPages = query.data?.pages ?? 1;
  const items = query.data?.items ?? [];

  return (
    <div className="animate-fade-up">
      <PageHeader
        title="Document library"
        description={`Upload files into ${workspace?.name ?? "your workspace"}. PDFs, Word documents, text, spreadsheets and images are parsed into page-aware chunks.`}
        actions={
          <>
            <Button variant="outline" onClick={() => { void query.refetch(); void quota.refetch(); }} loading={query.isFetching || quota.isFetching}>
              <RefreshCw className="h-4 w-4" /> Refresh
            </Button>
            <Button onClick={() => setUploadOpen(true)}>
              <Plus className="h-4 w-4" /> Upload
            </Button>
          </>
        }
      />

      {limits && (
        <Card className="mb-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <div>
              <p className="font-semibold">Your document quota</p>
              <p className="text-xs text-muted-foreground">Across all workspaces · {limits.used_documents} of {limits.max_documents} documents</p>
            </div>
            <span className="font-medium">{formatBytes(limits.used_storage_bytes)} / {formatBytes(limits.max_storage_bytes)}</span>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label="Personal storage used" aria-valuenow={limits.used_storage_bytes} aria-valuemin={0} aria-valuemax={Math.max(limits.max_storage_bytes, limits.used_storage_bytes)}>
            <div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.min(100, limits.used_storage_bytes / Math.max(1, limits.max_storage_bytes) * 100)}%` }} />
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            Maximum {formatBytes(limits.max_file_bytes)} per file. Duplicate files reuse the existing document. Delete documents to free space.
          </p>
        </Card>
      )}

      <Card className="mb-4 p-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
              placeholder="Search by name or tag…"
              className="pl-9"
              aria-label="Search documents"
            />
          </div>
          <Select
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
            aria-label="Filter by status"
            className="sm:w-48"
          >
            {STATUS_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value ? value.replace(/_/g, " ") : "All statuses"}
              </option>
            ))}
          </Select>
        </div>
      </Card>

      {query.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, index) => (
            <Skeleton key={index} className="h-16" />
          ))}
        </div>
      ) : query.isError ? (
        <EmptyState
          icon={<RefreshCw className="h-8 w-8 text-amber-500" />}
          title="Documents could not be loaded"
          description="Check that the API is reachable and your session is valid."
          action={<Button onClick={() => query.refetch()}>Retry</Button>}
        />
      ) : items.length ? (
        <>
          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-sm">
                <thead className="bg-muted/50 text-[11px] uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Document</th>
                    <th className="px-4 py-3 font-semibold">Status</th>
                    <th className="px-4 py-3 font-semibold">Pages</th>
                    <th className="px-4 py-3 font-semibold">Chunks</th>
                    <th className="px-4 py-3 font-semibold">Size</th>
                    <th className="px-4 py-3 font-semibold">Uploaded</th>
                    <th className="px-4 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {items.map((document) => (
                    <tr key={document.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3">
                        <Link href={`/documents/${document.id}`} className="flex items-center gap-3">
                          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-indigo-50 text-indigo-600">
                            {iconFor(document.extension)}
                          </span>
                          <span className="min-w-0">
                            <span className="block max-w-[320px] truncate font-medium">{document.name}</span>
                            <span className="flex flex-wrap items-center gap-1 text-[11px] text-muted-foreground">
                              <span>{document.extension.toUpperCase()}</span>
                              {document.tags.slice(0, 3).map((tag) => (
                                <Badge key={tag} variant="outline">{tag}</Badge>
                              ))}
                              {document.tags.length > 3 ? <span>+{document.tags.length - 3}</span> : null}
                            </span>
                          </span>
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={document.status} />
                        {document.error_message ? (
                          <p className="mt-1 max-w-[220px] text-[11px] text-red-600">{truncate(document.error_message, 90)}</p>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">{document.page_count || "—"}</td>
                      <td className="px-4 py-3 text-muted-foreground">{document.chunk_count || "—"}</td>
                      <td className="px-4 py-3 text-muted-foreground">{formatBytes(document.size_bytes)}</td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <span title={formatDate(document.created_at, true)}>{relativeTime(document.created_at)}</span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-1">
                          <Link
                            href={`/documents/${document.id}`}
                            className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                            aria-label="Open document"
                          >
                            <ArrowUpRight className="h-4 w-4" />
                          </Link>
                          <button
                            type="button"
                            onClick={() => setPendingDelete(document)}
                            className="rounded-md p-1.5 text-muted-foreground hover:bg-red-50 hover:text-red-600"
                            aria-label="Delete document"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {query.data?.total ?? items.length} document{(query.data?.total ?? items.length) === 1 ? "" : "s"} · page {page} of {totalPages}
            </span>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>
                Previous
              </Button>
              <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => setPage((value) => value + 1)}>
                Next
              </Button>
            </div>
          </div>
        </>
      ) : (
        <EmptyState
          icon={<UploadCloud className="h-9 w-9" />}
          title={search || status ? "No documents match these filters" : "Your library is empty"}
          description={
            search || status
              ? "Change the search or status filter to see more results."
              : "Upload a PDF, DOCX, TXT, CSV, XLSX, PNG or JPG. The pipeline parses, chunks, embeds and indexes it automatically."
          }
          action={
            <Button onClick={() => setUploadOpen(true)}>
              <Plus className="h-4 w-4" /> Upload your first document
            </Button>
          }
        />
      )}

      <Dialog
        open={uploadOpen}
        onOpenChange={(open) => {
          setUploadOpen(open);
          if (!open) {
            setFiles([]);
            setTags("");
          }
        }}
        title="Upload documents"
        description={limits ? `Maximum ${formatBytes(limits.max_file_bytes)} per file · ${limits.max_documents} documents per account · ${formatBytes(limits.max_storage_bytes)} total per account. Duplicate checksums are detected before indexing.` : "Duplicate checksums are detected before indexing. Upload limits are enforced by the API."}
        footer={
          <>
            <Button variant="ghost" onClick={() => setUploadOpen(false)}>Cancel</Button>
            <Button loading={upload.isPending} disabled={!files.length} onClick={() => upload.mutate()}>
              <UploadCloud className="h-4 w-4" /> Upload {files.length ? `${files.length} file${files.length > 1 ? "s" : ""}` : ""}
            </Button>
          </>
        }
      >
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (event.dataTransfer.files.length) addFiles(event.dataTransfer.files);
          }}
          className={cn(
            "rounded-xl border-2 border-dashed p-6 text-center transition",
            dragging ? "border-indigo-400 bg-indigo-50/60" : "border-border bg-muted/30",
          )}
        >
          <UploadCloud className="mx-auto h-8 w-8 text-indigo-500" />
          <p className="mt-2 text-sm font-medium">Drop files here or browse</p>
          <p className="mt-1 text-xs text-muted-foreground">PDF, DOCX, TXT, CSV, XLSX, PNG, JPG</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => fileInput.current?.click()}>
            Choose files
          </Button>
          <input
            ref={fileInput}
            type="file"
            multiple
            className="hidden"
            accept=".pdf,.docx,.txt,.csv,.xlsx,.xls,.png,.jpg,.jpeg"
            onChange={(event) => {
              if (event.target.files) addFiles(event.target.files);
              event.target.value = "";
            }}
          />
        </div>

        {files.length ? (
          <div className="mt-3 max-h-44 space-y-1.5 overflow-y-auto">
            {files.map((file, index) => (
              <div key={`${file.name}-${index}`} className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs">
                <File className="h-3.5 w-3.5 text-indigo-500" />
                <span className="min-w-0 flex-1 truncate">{file.name}</span>
                <span className="text-muted-foreground">{formatBytes(file.size)}</span>
                <button
                  type="button"
                  onClick={() => setFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))}
                  className="rounded p-0.5 text-muted-foreground hover:bg-red-50 hover:text-red-600"
                  aria-label={`Remove ${file.name}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        ) : null}

        <div className="mt-4">
          <label htmlFor="upload-tags" className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Tags (optional)
          </label>
          <Input
            id="upload-tags"
            value={tags}
            onChange={(event) => setTags(event.target.value)}
            placeholder="finance, q3, contract"
          />
          <p className="mt-1 text-[11px] text-muted-foreground">Comma-separated, up to 20 tags.</p>
        </div>
      </Dialog>

      <Dialog
        open={Boolean(pendingDelete)}
        onOpenChange={(open) => !open && setPendingDelete(null)}
        title="Delete document?"
        description="This permanently removes the document, its chunks, vectors and processing jobs from this workspace."
        footer={
          <>
            <Button variant="ghost" onClick={() => setPendingDelete(null)}>Cancel</Button>
            <Button
              variant="destructive"
              loading={remove.isPending}
              onClick={() => pendingDelete && remove.mutate(pendingDelete.id)}
            >
              <Trash2 className="h-4 w-4" /> Delete permanently
            </Button>
          </>
        }
      >
        <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
          <p className="font-medium">{pendingDelete?.name}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {pendingDelete?.chunk_count ?? 0} chunks · {formatBytes(pendingDelete?.size_bytes ?? 0)}
          </p>
        </div>
      </Dialog>
    </div>
  );
}
