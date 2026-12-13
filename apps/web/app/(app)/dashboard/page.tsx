"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock,
  Database,
  FileText,
  HardDrive,
  MessageSquareText,
  Plus,
  RefreshCw,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { api, formatBytes } from "@/lib/api";
import type { DashboardResponse } from "@/lib/types";
import { useWorkspace } from "@/components/providers";
import { PageHeader, SectionHeading } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { formatDate, relativeTime } from "@/lib/utils";

const PIE_COLORS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#f43f5e", "#8b5cf6", "#64748b"];

function StatCard({
  label,
  value,
  hint,
  icon,
  accent,
}: {
  label: string;
  value: string | number;
  hint?: string;
  icon: React.ReactNode;
  accent?: string;
}) {
  return (
    <Card className="overflow-hidden">
      <CardContent className="flex items-start gap-3 p-5">
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent ?? "bg-indigo-50 text-indigo-600"}`}>
          {icon}
        </span>
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight">{value}</p>
          {hint ? <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{hint}</p> : null}
        </div>
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const { workspace, workspaceId, loading: workspaceLoading } = useWorkspace();

  const query = useQuery({
    queryKey: ["dashboard", workspaceId],
    queryFn: () => api<DashboardResponse>(`/analytics/dashboard?workspace_id=${workspaceId}`),
    enabled: Boolean(workspaceId),
    refetchInterval: 60_000,
  });

  if (workspaceLoading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <Skeleton key={index} className="h-28" />
        ))}
      </div>
    );
  }

  if (!workspaceId) {
    return (
      <EmptyState
        icon={<Database className="h-8 w-8" />}
        title="No workspace available"
        description="Create or join a workspace before uploading documents."
      />
    );
  }

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-20" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-28" />
          ))}
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-80 lg:col-span-2" />
          <Skeleton className="h-80" />
        </div>
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <EmptyState
        icon={<TriangleAlert className="h-8 w-8 text-amber-500" />}
        title="Dashboard unavailable"
        description="The analytics endpoint could not be reached. Check that the API is running."
        action={<Button onClick={() => query.refetch()} loading={query.isFetching}><RefreshCw className="h-4 w-4" /> Retry</Button>}
      />
    );
  }

  const data = query.data;
  const stats = data.stats;
  const storagePct = stats.storage_quota_bytes
    ? Math.min(100, Math.round((stats.storage_bytes / stats.storage_quota_bytes) * 100))
    : 0;
  const provider = data.provider_health as {
    provider?: string;
    model?: string;
    status?: string;
    configured?: boolean;
    label?: string;
  };

  return (
    <div className="animate-fade-up">
      <PageHeader
        title={`Welcome to ${workspace?.name ?? "your workspace"}`}
        description="A snapshot of documents, retrieval activity and the health of your AI provider."
        actions={
          <>
            <Button variant="outline" onClick={() => query.refetch()} loading={query.isFetching}>
              <RefreshCw className="h-4 w-4" /> Refresh
            </Button>
            <Link href="/documents">
              <Button><Plus className="h-4 w-4" /> Upload document</Button>
            </Link>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Documents"
          value={stats.total_documents}
          hint={`${stats.indexed_documents} indexed · ${stats.processing_documents} processing`}
          icon={<FileText className="h-5 w-5" />}
        />
        <StatCard
          label="Questions asked"
          value={stats.total_questions}
          hint={`${stats.questions_this_week} in the last 7 days`}
          icon={<MessageSquareText className="h-5 w-5" />}
          accent="bg-sky-50 text-sky-600"
        />
        <StatCard
          label="Active conversations"
          value={stats.active_conversations}
          hint={`${stats.documents_this_week} new documents this week`}
          icon={<Bot className="h-5 w-5" />}
          accent="bg-emerald-50 text-emerald-600"
        />
        <StatCard
          label="Your storage used"
          value={formatBytes(stats.storage_bytes)}
          hint={`${storagePct}% of ${formatBytes(stats.storage_quota_bytes)} quota`}
          icon={<HardDrive className="h-5 w-5" />}
          accent="bg-amber-50 text-amber-600"
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <h2 className="text-sm font-semibold">Weekly activity</h2>
              <p className="text-xs text-muted-foreground">Documents added and questions asked</p>
            </div>
            <Badge variant="primary">last 7 days</Badge>
          </CardHeader>
          <CardContent>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.weekly_activity} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <defs>
                    <linearGradient id="questions" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="documents" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      borderRadius: 12,
                      border: "1px solid #e2e8f0",
                      fontSize: 12,
                      boxShadow: "0 10px 30px rgba(15,23,42,.08)",
                    }}
                  />
                  <Area type="monotone" dataKey="questions" stroke="#4f46e5" strokeWidth={2} fill="url(#questions)" />
                  <Area type="monotone" dataKey="documents" stroke="#0ea5e9" strokeWidth={2} fill="url(#documents)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold">Document types</h2>
            <p className="text-xs text-muted-foreground">Indexed by file extension</p>
          </CardHeader>
          <CardContent>
            {data.type_distribution.length ? (
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.type_distribution}
                      dataKey="count"
                      nameKey="extension"
                      innerRadius={55}
                      outerRadius={85}
                      paddingAngle={2}
                    >
                      {data.type_distribution.map((entry, index) => (
                        <Cell key={entry.extension} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className="mt-2 flex flex-wrap justify-center gap-2">
                  {data.type_distribution.map((entry, index) => (
                    <span key={entry.extension} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                      <span className="h-2 w-2 rounded-full" style={{ background: PIE_COLORS[index % PIE_COLORS.length] }} />
                      {entry.extension || "other"} · {entry.count}
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex h-64 flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground">
                <FileText className="h-8 w-8 text-slate-300" />
                Upload a document to populate this chart.
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Recent documents</h2>
              <p className="text-xs text-muted-foreground">Latest uploads in this workspace</p>
            </div>
            <Link href="/documents" className="text-xs font-semibold text-primary hover:underline">
              View all
            </Link>
          </CardHeader>
          <CardContent className="space-y-2">
            {data.recent_documents.length ? (
              data.recent_documents.map((document) => (
                <Link
                  key={document.id}
                  href={`/documents/${document.id}`}
                  className="flex items-center gap-3 rounded-xl border border-transparent p-2.5 transition hover:border-border hover:bg-muted/50"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-indigo-50 text-indigo-600">
                    <FileText className="h-4 w-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{document.name}</span>
                    <span className="block text-[11px] text-muted-foreground">
                      {document.extension.toUpperCase()} · {formatBytes(document.size_bytes)} · {relativeTime(document.created_at)}
                    </span>
                  </span>
                  <StatusBadge status={document.status} />
                  <ArrowUpRight className="h-4 w-4 text-muted-foreground" />
                </Link>
              ))
            ) : (
              <EmptyState
                icon={<FileText className="h-7 w-7" />}
                title="No documents yet"
                description="Upload a PDF, DOCX, spreadsheet or image to start asking questions."
                action={<Link href="/documents"><Button size="sm"><Plus className="h-3.5 w-3.5" /> Upload</Button></Link>}
                className="border-0 py-8"
              />
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <h2 className="text-sm font-semibold">Provider</h2>
              <Badge variant={provider.configured === false ? "warning" : "success"}>
                {provider.status ?? (provider.configured === false ? "not configured" : "ok")}
              </Badge>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Provider</span>
                <span className="font-medium">{provider.provider ?? "unknown"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Model</span>
                <span className="max-w-[160px] truncate font-mono text-[11px]">{provider.model ?? "—"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Processing jobs</span>
                <span className="font-medium">{data.processing_jobs}</span>
              </div>
              <p className="rounded-lg bg-muted/60 p-2 text-[11px] leading-4 text-muted-foreground">
                {provider.label ?? "The active provider is used for chat and AI Studio generation."}
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <h2 className="text-sm font-semibold">Recent conversations</h2>
              <Link href="/chat" className="text-xs font-semibold text-primary hover:underline">Open</Link>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {data.recent_conversations.length ? (
                data.recent_conversations.map((conversation) => (
                  <Link
                    key={conversation.id}
                    href={`/chat?c=${conversation.id}`}
                    className="flex items-center gap-2 rounded-lg p-2 hover:bg-muted"
                  >
                    <MessageSquareText className="h-4 w-4 shrink-0 text-indigo-500" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-xs font-medium">{conversation.title}</span>
                      <span className="block text-[10px] text-muted-foreground">
                        {conversation.message_count} messages · {relativeTime(conversation.updated_at)}
                      </span>
                    </span>
                  </Link>
                ))
              ) : (
                <p className="py-4 text-center text-xs text-muted-foreground">No conversations yet.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        {[
          {
            title: "Ask with citations",
            body: "Start a conversation and verify every claim against its source passage.",
            href: "/chat",
            icon: <Bot className="h-4 w-4" />,
            cta: "Open chat",
          },
          {
            title: "Generate a summary",
            body: "Executive summary, key points or action items in one pass.",
            href: "/studio",
            icon: <Sparkles className="h-4 w-4" />,
            cta: "Open AI Studio",
          },
          {
            title: "Inspect activity",
            body: "Latency, token usage and feedback across the workspace.",
            href: "/analytics",
            icon: <Clock className="h-4 w-4" />,
            cta: "View analytics",
          },
        ].map((item) => (
          <Card key={item.title} className="transition hover:border-indigo-200 hover:shadow-md">
            <CardContent className="p-4">
              <span className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-50 text-indigo-600">{item.icon}</span>
              <h3 className="mt-3 text-sm font-semibold">{item.title}</h3>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{item.body}</p>
              <Link href={item.href} className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
                {item.cta} <ArrowUpRight className="h-3 w-3" />
              </Link>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
