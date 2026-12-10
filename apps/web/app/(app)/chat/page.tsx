"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  MessageSquarePlus,
  Plus,
  Quote,
  Send,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import { api, apiText, ApiError, downloadDocument, streamChat } from "@/lib/api";
import type { Citation, Chunk, Conversation, ConversationDetail, Document, Message, Page } from "@/lib/types";
import { useWorkspace } from "@/components/providers";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { CitationText } from "@/components/citation-text";
import { EmptyState, Skeleton, Spinner } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { cn, relativeTime, titleCase, truncate } from "@/lib/utils";

interface ChunkContext {
  chunk: {
    id: string;
    document_id: string;
    document_name: string;
    page_number: number | null;
    section: string | null;
    content: string;
    chunk_index: number;
  };
  document: { id: string; name: string; extension: string; mime_type: string };
  neighbours: { id: string; chunk_index: number; page_number: number | null; content: string }[];
}

function ScopeChips({ conversation }: { conversation: Conversation }) {
  const documents = useQuery({
    queryKey: ["scope-documents", conversation.workspace_id, conversation.document_ids.join(",")],
    queryFn: () => api<Page<Document>>(`/documents?workspace_id=${conversation.workspace_id}&page_size=100`),
    enabled: conversation.document_ids.length > 0,
  });
  const names = new Map((documents.data?.items ?? []).map((item) => [item.id, item.name]));
  if (!conversation.document_ids.length) {
    return <Badge variant="outline">Whole workspace</Badge>;
  }
  return (
    <>
      {conversation.document_ids.slice(0, 2).map((id) => (
        <Badge key={id} variant="outline">{truncate(names.get(id) ?? "Document", 26)}</Badge>
      ))}
      {conversation.document_ids.length > 2 ? (
        <Badge variant="outline">+{conversation.document_ids.length - 2}</Badge>
      ) : null}
    </>
  );
}

function AssistantMeta({ message }: { message: Message }) {
  const retrieval = message.retrieval_meta ?? {};
  const counts = retrieval as { after_dedupe?: number; passed_threshold?: number; reranker?: string };
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
      {message.grounded ? (
        <span className="inline-flex items-center gap-1 text-emerald-600"><CheckCircle2 className="h-3 w-3" /> grounded</span>
      ) : (
        <span className="inline-flex items-center gap-1 text-amber-600"><AlertTriangle className="h-3 w-3" /> not grounded</span>
      )}
      {message.citations.length ? <span>{message.citations.length} citation{message.citations.length > 1 ? "s" : ""}</span> : null}
      {counts.after_dedupe != null ? <span>{counts.after_dedupe} candidates</span> : null}
      {counts.reranker ? <span>reranker: {counts.reranker}</span> : null}
      {message.provider ? <span>{message.provider}</span> : null}
      {message.latency_ms != null ? <span>{Math.round(message.latency_ms)} ms</span> : null}
      {message.is_error ? <Badge variant="danger">error</Badge> : null}
    </div>
  );
}

function MessageBubble({
  message,
  onCitation,
  onFeedback,
  feedbackPending,
}: {
  message: Message;
  onCitation: (chunkId: string) => void;
  onFeedback: (messageId: string, rating: number) => void;
  feedbackPending: boolean;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-3 text-sm text-white shadow-sm">
          <p className="whitespace-pre-wrap leading-6">{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-sky-500 text-white shadow-sm">
        <Sparkles className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className={cn("rounded-2xl rounded-tl-md border px-4 py-3 shadow-sm", message.is_error ? "border-red-200 bg-red-50" : "border-border bg-card")}>
          <CitationText content={message.content} onCitation={onCitation} />
          {message.citations.length ? (
            <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border/70 pt-2">
              {message.citations.map((citation, index) => (
                <button
                  key={`${citation.id ?? citation.chunk_id ?? index}`}
                  type="button"
                  onClick={() => citation.chunk_id && onCitation(citation.chunk_id)}
                  className="inline-flex max-w-full items-center gap-1 rounded-md border border-indigo-100 bg-indigo-50/70 px-2 py-1 text-[10px] font-medium text-indigo-700 hover:bg-indigo-100"
                  title={citation.quote}
                >
                  <Quote className="h-3 w-3 shrink-0" />
                  <span className="truncate">{citation.document_name}{citation.page_number ? ` · p.${citation.page_number}` : ""}</span>
                </button>
              ))}
            </div>
          ) : null}
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <AssistantMeta message={message} />
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={feedbackPending}
                onClick={() => onFeedback(message.id, 1)}
                className={cn(
                  "rounded-md p-1 text-muted-foreground hover:bg-emerald-50 hover:text-emerald-600",
                  message.feedback === 1 && "bg-emerald-50 text-emerald-600",
                )}
                aria-label="Helpful answer"
              >
                <ThumbsUp className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                disabled={feedbackPending}
                onClick={() => onFeedback(message.id, -1)}
                className={cn(
                  "rounded-md p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600",
                  message.feedback === -1 && "bg-red-50 text-red-600",
                )}
                aria-label="Unhelpful answer"
              >
                <ThumbsDown className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          {message.rewritten_query ? (
            <p className="mt-2 text-[10px] text-muted-foreground">
              Follow-up rewritten for retrieval: <span className="italic">{message.rewritten_query}</span>
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function ChatView() {
  const { workspace, workspaceId } = useWorkspace();
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeId = searchParams.get("c");
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [input, setInput] = React.useState("");
  const [streaming, setStreaming] = React.useState(false);
  const [streamText, setStreamText] = React.useState("");
  const [streamMeta, setStreamMeta] = React.useState<Record<string, unknown> | null>(null);
  const [streamSources, setStreamSources] = React.useState<Citation[]>([]);
  const [pendingUser, setPendingUser] = React.useState<string | null>(null);
  const [selectedCitation, setSelectedCitation] = React.useState<Citation | null>(null);
  const [newOpen, setNewOpen] = React.useState(false);
  const [newTitle, setNewTitle] = React.useState("");
  const [selectedDocs, setSelectedDocs] = React.useState<string[]>([]);
  const [deleteTarget, setDeleteTarget] = React.useState<Conversation | null>(null);
  const abortRef = React.useRef<AbortController | null>(null);
  const bottomRef = React.useRef<HTMLDivElement>(null);

  const conversationsQuery = useQuery({
    queryKey: ["conversations", workspaceId],
    queryFn: () => api<Conversation[]>(`/conversations?workspace_id=${workspaceId}`),
    enabled: Boolean(workspaceId),
  });

  const detailQuery = useQuery({
    queryKey: ["conversation", activeId],
    queryFn: () => api<ConversationDetail>(`/conversations/${activeId}`),
    enabled: Boolean(activeId),
  });

  const documentsQuery = useQuery({
    queryKey: ["documents-for-chat", workspaceId],
    queryFn: () => api<Page<Document>>(`/documents?workspace_id=${workspaceId}&page_size=100&status=indexed`),
    enabled: Boolean(workspaceId) && newOpen,
  });

  const suggestionsQuery = useQuery({
    queryKey: ["chat-suggestions", workspaceId],
    queryFn: () => api<string[]>(`/conversations/suggestions?workspace_id=${workspaceId}`),
    enabled: Boolean(workspaceId) && Boolean(activeId),
  });

  const chunkQuery = useQuery({
    queryKey: ["chunk", selectedCitation?.chunk_id],
    queryFn: () => api<ChunkContext>(`/chunks/${selectedCitation?.chunk_id}`),
    enabled: Boolean(selectedCitation?.chunk_id),
  });

  const createConversation = useMutation({
    mutationFn: () =>
      api<Conversation>("/conversations", {
        method: "POST",
        body: {
          workspace_id: workspaceId,
          title: newTitle.trim() || undefined,
          document_ids: selectedDocs,
        },
      }),
    onSuccess: (conversation) => {
      setNewOpen(false);
      setNewTitle("");
      setSelectedDocs([]);
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      router.push(`/chat?c=${conversation.id}`);
    },
    onError: (error) =>
      toast({
        title: "Conversation could not be created",
        description: error instanceof ApiError ? error.message : "Try again.",
        variant: "error",
      }),
  });

  const removeConversation = useMutation({
    mutationFn: (id: string) => api(`/conversations/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      if (deleteTarget?.id === activeId) router.push("/chat");
      toast({ title: "Conversation deleted", variant: "success" });
    },
    onError: (error) =>
      toast({
        title: "Delete failed",
        description: error instanceof ApiError ? error.message : "Try again.",
        variant: "error",
      }),
  });

  const feedback = useMutation({
    mutationFn: ({ messageId, rating }: { messageId: string; rating: number }) =>
      api(`/messages/${messageId}/feedback`, { method: "POST", body: { rating } }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversation", activeId] });
      toast({ title: "Feedback saved", variant: "success" });
    },
    onError: (error) =>
      toast({
        title: "Feedback failed",
        description: error instanceof ApiError ? error.message : "Try again.",
        variant: "error",
      }),
  });

  const send = async (content: string) => {
    if (!activeId || !content.trim() || streaming) return;
    const question = content.trim();
    setInput("");
    setPendingUser(question);
    setStreamText("");
    setStreamMeta(null);
    setStreamSources([]);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    let failed: string | null = null;
    try {
      await streamChat(
        activeId,
        { content: question },
        {
          onEvent: (event, data) => {
            if (event === "token") {
              const text = typeof data.text === "string" ? data.text : "";
              if (text) setStreamText((current) => current + text);
            } else if (event === "meta") {
              setStreamMeta(data);
            } else if (event === "retrieval") {
              setStreamMeta((current) => ({ ...(current ?? {}), retrieval: data }));
            } else if (event === "sources") {
              setStreamSources(Array.isArray(data.sources) ? (data.sources as Citation[]) : []);
            } else if (event === "final") {
              if (typeof data.content === "string") setStreamText(data.content);
              if (Array.isArray(data.citations)) setStreamSources(data.citations as Citation[]);
            } else if (event === "error") {
              failed = typeof data.message === "string" ? data.message : "Generation failed.";
            }
          },
        },
        controller.signal,
      );
    } catch (error) {
      if ((error as Error).name !== "AbortError") {
        failed = error instanceof ApiError ? error.message : "The answer stream was interrupted.";
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      await queryClient.invalidateQueries({ queryKey: ["conversation", activeId] });
      await queryClient.invalidateQueries({ queryKey: ["conversations", workspaceId] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard", workspaceId] });
      setPendingUser(null);
      setStreamText("");
      setStreamMeta(null);
      setStreamSources([]);
    }

    if (failed) {
      toast({ title: "Answer failed", description: failed, variant: "error" });
    }
  };

  const stop = () => {
    abortRef.current?.abort();
  };

  const exportConversation = async () => {
    if (!activeId) return;
    try {
      const text = await apiText(`/conversations/${activeId}/export`);
      const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `docmind-conversation-${activeId.slice(0, 8)}.md`;
      anchor.click();
      URL.revokeObjectURL(url);
      toast({ title: "Conversation exported", variant: "success" });
    } catch (error) {
      toast({
        title: "Export failed",
        description: error instanceof ApiError ? error.message : "Try again.",
        variant: "error",
      });
    }
  };

  React.useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [detailQuery.data?.messages.length, streamText, pendingUser]);

  React.useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const conversations = conversationsQuery.data ?? [];
  const conversation = detailQuery.data;
  const messages = conversation?.messages ?? [];
  const suggestions = suggestionsQuery.data ?? [];

  return (
    <div className="grid gap-4 xl:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="hidden xl:block">
        <Card className="sticky top-20 flex max-h-[calc(100vh-6rem)] flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-border p-3">
            <h2 className="text-xs font-bold uppercase tracking-wide text-muted-foreground">Conversations</h2>
            <Button size="icon" variant="outline" className="h-7 w-7" onClick={() => setNewOpen(true)} aria-label="New conversation">
              <Plus className="h-3.5 w-3.5" />
            </Button>
          </div>
          <div className="flex-1 overflow-y-auto p-2 scrollbar-thin">
            {conversationsQuery.isLoading ? (
              <div className="space-y-2 p-1">{Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-12" />)}</div>
            ) : conversations.length ? (
              conversations.map((item) => (
                <div
                  key={item.id}
                  className={cn(
                    "group flex items-start gap-1 rounded-lg p-2 transition",
                    item.id === activeId ? "bg-indigo-50" : "hover:bg-muted",
                  )}
                >
                  <Link href={`/chat?c=${item.id}`} className="min-w-0 flex-1">
                    <p className={cn("truncate text-xs font-medium", item.id === activeId ? "text-indigo-800" : "text-foreground")}>
                      {item.title || "New conversation"}
                    </p>
                    <p className="mt-0.5 text-[10px] text-muted-foreground">
                      {item.message_count} messages · {relativeTime(item.updated_at)}
                    </p>
                  </Link>
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(item)}
                    className="rounded p-1 text-muted-foreground opacity-0 hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                    aria-label="Delete conversation"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              ))
            ) : (
              <p className="p-4 text-center text-xs text-muted-foreground">No conversations yet.</p>
            )}
          </div>
        </Card>
      </aside>

      <div className="flex min-h-[calc(100vh-11rem)] min-w-0 flex-col">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="truncate text-lg font-bold tracking-tight">
                {conversation?.title || "Ask DocMind"}
              </h1>
              {conversation ? <Badge variant="primary">{conversation.provider ?? "provider"}</Badge> : null}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              {conversation ? <ScopeChips conversation={conversation} /> : (
                <span className="text-xs text-muted-foreground">Select a conversation or start a new one.</span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => setNewOpen(true)}>
              <MessageSquarePlus className="h-3.5 w-3.5" /> New
            </Button>
            {activeId ? (
              <>
                <Button size="sm" variant="outline" onClick={exportConversation}>
                  <Download className="h-3.5 w-3.5" /> Export
                </Button>
                <Button size="sm" variant="outline" onClick={() => setSelectedCitation(messages.at(-1)?.citations[0] ?? null)} disabled={!messages.at(-1)?.citations.length}>
                  <BookOpen className="h-3.5 w-3.5" /> Sources
                </Button>
              </>
            ) : null}
          </div>
        </div>

        <div className="grid min-w-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <Card className="flex min-h-[560px] flex-col overflow-hidden">
            <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-5 scrollbar-thin">
              {!activeId ? (
                <EmptyState
                  icon={<Sparkles className="h-9 w-9 text-indigo-500" />}
                  title="Ask a question about your documents"
                  description="Create a conversation, choose the documents to search, and every answer will arrive with validated source citations."
                  action={<Button onClick={() => setNewOpen(true)}><Plus className="h-4 w-4" /> Start a conversation</Button>}
                  className="border-0"
                />
              ) : detailQuery.isLoading ? (
                <div className="space-y-4">
                  <Skeleton className="ml-auto h-16 w-2/3" />
                  <Skeleton className="h-32 w-5/6" />
                </div>
              ) : detailQuery.isError ? (
                <EmptyState
                  icon={<AlertTriangle className="h-8 w-8 text-amber-500" />}
                  title="Conversation unavailable"
                  description="It may belong to another workspace or have been deleted."
                  action={<Button variant="outline" onClick={() => router.push("/chat")}>Back to chat</Button>}
                  className="border-0"
                />
              ) : messages.length === 0 && !pendingUser ? (
                <div className="mx-auto max-w-xl py-8">
                  <div className="text-center">
                    <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-sky-500 text-white shadow-lg shadow-indigo-500/20">
                      <Sparkles className="h-6 w-6" />
                    </span>
                    <h2 className="mt-4 text-lg font-semibold">What do you want to know?</h2>
                    <p className="mt-1 text-sm text-muted-foreground">
                      Answers are generated from {conversation?.document_ids.length ? "the selected documents" : "the whole workspace"} and include page-level citations.
                    </p>
                  </div>
                  <div className="mt-5 grid gap-2">
                    {(suggestions.length ? suggestions : [
                      "Summarise the most important findings.",
                      "What changed compared with the previous period?",
                      "List every date, amount and owner in the document.",
                      "What risks or obligations are called out?",
                    ]).slice(0, 4).map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        onClick={() => void send(suggestion)}
                        className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card px-3 py-2.5 text-left text-sm hover:border-indigo-200 hover:bg-indigo-50/40"
                      >
                        <span>{suggestion}</span>
                        <Send className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <>
                  {messages.map((message) => (
                    <MessageBubble
                      key={message.id}
                      message={message}
                      onCitation={(chunkId) => {
                        const citation = message.citations.find((item) => item.chunk_id === chunkId);
                        if (citation) setSelectedCitation(citation);
                      }}
                      onFeedback={(messageId, rating) => feedback.mutate({ messageId, rating })}
                      feedbackPending={feedback.isPending}
                    />
                  ))}

                  {pendingUser ? (
                    <div className="flex justify-end">
                      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-3 text-sm text-white opacity-90">
                        <p className="whitespace-pre-wrap leading-6">{pendingUser}</p>
                      </div>
                    </div>
                  ) : null}

                  {(streaming || streamText) && pendingUser ? (
                    <div className="flex gap-3">
                      <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-sky-500 text-white shadow-sm">
                        <Sparkles className="h-4 w-4" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="rounded-2xl rounded-tl-md border border-border bg-card px-4 py-3 shadow-sm">
                          {streamText ? (
                            <CitationText
                              content={streamText}
                              onCitation={(chunkId) => {
                                const citation = streamSources.find((item) => item.chunk_id === chunkId);
                                if (citation) setSelectedCitation(citation);
                              }}
                            />
                          ) : (
                            <div className="flex items-center gap-2 py-1 text-sm text-muted-foreground">
                              <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                              Retrieving evidence and drafting an answer…
                            </div>
                          )}
                          {streamMeta && typeof streamMeta.rewritten_query === "string" && streamMeta.rewritten_query ? (
                            <p className="mt-2 text-[10px] text-muted-foreground">Rewritten: {streamMeta.rewritten_query}</p>
                          ) : null}
                          {streamSources.length ? (
                            <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border/70 pt-2">
                              {streamSources.map((citation, index) => (
                                <button
                                  key={`${citation.chunk_id ?? index}`}
                                  type="button"
                                  onClick={() => citation.chunk_id && setSelectedCitation(citation)}
                                  className="rounded-md border border-indigo-100 bg-indigo-50/70 px-2 py-1 text-[10px] font-medium text-indigo-700"
                                >
                                  {citation.document_name}{citation.page_number ? ` · p.${citation.page_number}` : ""}
                                </button>
                              ))}
                            </div>
                          ) : null}
                        </div>
                        <div className="mt-2 flex items-center gap-2 text-[10px] text-muted-foreground">
                          {streaming ? (
                            <>
                              <Loader2 className="h-3 w-3 animate-spin" /> streaming answer
                              <button type="button" onClick={stop} className="inline-flex items-center gap-1 rounded border border-border px-1.5 py-0.5 hover:bg-muted">
                                <Square className="h-2.5 w-2.5" /> Stop
                              </button>
                            </>
                          ) : (
                            <span>Answer finalized</span>
                          )}
                        </div>
                      </div>
                    </div>
                  ) : null}
                  <div ref={bottomRef} />
                </>
              )}
            </div>

            <div className="border-t border-border bg-muted/20 p-3">
              <div className="flex items-end gap-2">
                <Textarea
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      if (!streaming) void send(input);
                    }
                  }}
                  placeholder={activeId ? "Ask a follow-up question… (Enter to send, Shift+Enter for a new line)" : "Start a conversation to ask a question."}
                  disabled={!activeId || streaming}
                  className="min-h-11 max-h-40 resize-none"
                  rows={1}
                />
                {streaming ? (
                  <Button variant="outline" size="icon" onClick={stop} aria-label="Stop generating">
                    <Square className="h-4 w-4" />
                  </Button>
                ) : (
                  <Button size="icon" onClick={() => void send(input)} disabled={!activeId || !input.trim()} aria-label="Send message">
                    <Send className="h-4 w-4" />
                  </Button>
                )}
              </div>
              <p className="mt-1.5 text-[10px] text-muted-foreground">
                DocMind answers only from retrieved passages. Verify critical facts by opening the cited source.
              </p>
            </div>
          </Card>

          <aside className="hidden lg:block">
            <Card className="sticky top-20 max-h-[calc(100vh-6rem)] overflow-y-auto p-4 scrollbar-thin">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-xs font-bold uppercase tracking-wide text-muted-foreground">Source viewer</h2>
                {selectedCitation ? (
                  <button type="button" onClick={() => setSelectedCitation(null)} className="rounded p-0.5 text-muted-foreground hover:bg-muted" aria-label="Close source">
                    <X className="h-3.5 w-3.5" />
                  </button>
                ) : null}
              </div>
              {!selectedCitation ? (
                <div className="rounded-xl border border-dashed border-border p-5 text-center">
                  <Quote className="mx-auto h-7 w-7 text-slate-300" />
                  <p className="mt-2 text-xs font-medium">No source selected</p>
                  <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                    Click a citation in an answer to inspect the exact passage, page and surrounding chunks.
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  <div>
                    <p className="text-sm font-semibold">{selectedCitation.document_name}</p>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {selectedCitation.page_number ? `Page ${selectedCitation.page_number}` : "No page number"}
                      {selectedCitation.section ? ` · ${selectedCitation.section}` : ""}
                      {` · score ${selectedCitation.score.toFixed(3)}`}
                    </p>
                  </div>
                  <blockquote className="rounded-lg border-l-4 border-indigo-300 bg-indigo-50/50 p-3 text-xs leading-6 text-slate-700">
                    {selectedCitation.quote}
                  </blockquote>
                  {chunkQuery.isLoading ? (
                    <div className="space-y-2"><Skeleton className="h-16" /><Skeleton className="h-16" /></div>
                  ) : chunkQuery.data ? (
                    <div className="space-y-3">
                      <div>
                        <p className="mb-1 text-[10px] font-bold uppercase tracking-wide text-muted-foreground">Exact chunk #{chunkQuery.data.chunk.chunk_index}</p>
                        <p className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border bg-muted/30 p-2.5 text-[11px] leading-5 scrollbar-thin">
                          {chunkQuery.data.chunk.content}
                        </p>
                      </div>
                      {chunkQuery.data.neighbours.length > 1 ? (
                        <div>
                          <p className="mb-1 text-[10px] font-bold uppercase tracking-wide text-muted-foreground">Surrounding context</p>
                          <div className="space-y-1.5">
                            {chunkQuery.data.neighbours.map((neighbour) => (
                              <p key={neighbour.id} className={cn("max-h-24 overflow-y-auto rounded border p-2 text-[10px] leading-4 scrollbar-thin", neighbour.id === selectedCitation.chunk_id ? "border-indigo-200 bg-indigo-50/40" : "border-border bg-card")}>
                                <span className="font-semibold">#{neighbour.chunk_index}</span> {truncate(neighbour.content, 220)}
                              </p>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  <div className="flex flex-col gap-2">
                    {selectedCitation.document_id ? (
                      <>
                        <Link href={`/documents/${selectedCitation.document_id}`}>
                          <Button variant="outline" size="sm" className="w-full">
                            <ExternalLink className="h-3.5 w-3.5" /> Open document
                          </Button>
                        </Link>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="w-full"
                          onClick={() => downloadDocument(selectedCitation.document_id as string, selectedCitation.document_name)}
                        >
                          <Download className="h-3.5 w-3.5" /> Download original
                        </Button>
                      </>
                    ) : null}
                  </div>
                </div>
              )}
            </Card>
          </aside>
        </div>
      </div>

      <Dialog
        open={newOpen}
        onOpenChange={setNewOpen}
        title="New conversation"
        description="Choose which indexed documents this conversation can retrieve from. Leave empty to search the whole workspace."
        footer={
          <>
            <Button variant="ghost" onClick={() => setNewOpen(false)}>Cancel</Button>
            <Button loading={createConversation.isPending} onClick={() => createConversation.mutate()}>
              Start conversation
            </Button>
          </>
        }
      >
        <div>
          <label htmlFor="conversation-title" className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Title (optional)
          </label>
          <Input id="conversation-title" value={newTitle} onChange={(event) => setNewTitle(event.target.value)} placeholder="Q3 board questions" />
        </div>
        <div className="mt-4">
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Document scope</p>
          {documentsQuery.isLoading ? (
            <Skeleton className="h-24" />
          ) : documentsQuery.data?.items.length ? (
            <div className="max-h-52 space-y-1 overflow-y-auto rounded-lg border border-border p-2 scrollbar-thin">
              {documentsQuery.data.items.map((document) => (
                <label key={document.id} className="flex cursor-pointer items-center gap-2 rounded-md p-1.5 text-sm hover:bg-muted">
                  <input
                    type="checkbox"
                    checked={selectedDocs.includes(document.id)}
                    onChange={(event) =>
                      setSelectedDocs((current) =>
                        event.target.checked ? [...current, document.id] : current.filter((id) => id !== document.id),
                      )
                    }
                    className="h-4 w-4 rounded border-border text-indigo-600"
                  />
                  <FileText className="h-3.5 w-3.5 text-indigo-500" />
                  <span className="min-w-0 flex-1 truncate">{document.name}</span>
                  <StatusBadge status={document.status} />
                </label>
              ))}
            </div>
          ) : (
            <p className="rounded-lg border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
              No indexed documents yet. Upload one to scope retrieval.
            </p>
          )}
          <p className="mt-1.5 text-[11px] text-muted-foreground">
            {selectedDocs.length ? `${selectedDocs.length} document${selectedDocs.length > 1 ? "s" : ""} selected` : "No scope selected — retrieval spans the whole workspace."}
          </p>
        </div>
      </Dialog>

      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Delete conversation?"
        description="Messages, citations and feedback in this conversation will be removed."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>Cancel</Button>
            <Button variant="destructive" loading={removeConversation.isPending} onClick={() => deleteTarget && removeConversation.mutate(deleteTarget.id)}>
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          </>
        }
      >
        <p className="rounded-lg border border-border bg-muted/40 p-3 text-sm">{deleteTarget?.title || "New conversation"}</p>
      </Dialog>

      {selectedCitation && selectedCitation.document_id ? (
        <div className="fixed bottom-4 left-4 right-4 z-40 lg:hidden">
          <Card className="max-h-[60vh] overflow-y-auto p-4 shadow-xl">
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold">{selectedCitation.document_name}</p>
              <button type="button" onClick={() => setSelectedCitation(null)} aria-label="Close source"><X className="h-4 w-4" /></button>
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {selectedCitation.page_number ? `Page ${selectedCitation.page_number}` : "No page number"} · score {selectedCitation.score.toFixed(3)}
            </p>
            <blockquote className="mt-2 rounded-lg border-l-4 border-indigo-300 bg-indigo-50/50 p-3 text-xs leading-5">{selectedCitation.quote}</blockquote>
            <Link href={`/documents/${selectedCitation.document_id}`} className="mt-3 block">
              <Button variant="outline" size="sm" className="w-full"><ExternalLink className="h-3.5 w-3.5" /> Open document</Button>
            </Link>
          </Card>
        </div>
      ) : null}
    </div>
  );
}

export default function ChatPage() {
  return (
    <React.Suspense fallback={<div className="space-y-4"><Skeleton className="h-20" /><Skeleton className="h-96" /></div>}>
      <ChatView />
    </React.Suspense>
  );
}
