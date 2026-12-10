"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, AlertTriangle, Clock, Database, RefreshCw, ThumbsDown, ThumbsUp, Timer, Zap } from "lucide-react";
import { api, formatBytes } from "@/lib/api";
import type { AnalyticsResponse } from "@/lib/types";
import { useWorkspace } from "@/components/providers";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { titleCase } from "@/lib/utils";

const RANGES = [7, 30, 90];

function MiniStat({ label, value, hint, icon }: { label: string; value: string; hint?: string; icon: React.ReactNode }) {
  return (
    <Card>
      <CardContent className="flex items-start gap-3 p-4">
        <span className="grid h-9 w-9 place-items-center rounded-lg bg-indigo-50 text-indigo-600">{icon}</span>
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground">{label}</p>
          <p className="text-xl font-bold tracking-tight">{value}</p>
          {hint ? <p className="text-[10px] text-muted-foreground">{hint}</p> : null}
        </div>
      </CardContent>
    </Card>
  );
}

export default function AnalyticsPage() {
  const { workspaceId, workspace } = useWorkspace();
  const [days, setDays] = React.useState(30);

  const query = useQuery({
    queryKey: ["analytics", workspaceId, days],
    queryFn: () => api<AnalyticsResponse>(`/analytics/workspace?workspace_id=${workspaceId}&days=${days}`),
    enabled: Boolean(workspaceId),
  });

  if (!workspaceId) {
    return <EmptyState icon={<Database className="h-8 w-8" />} title="No workspace selected" description="Choose a workspace to view analytics." />;
  }

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-24" />)}</div>
        <Skeleton className="h-80" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <EmptyState
        icon={<AlertTriangle className="h-8 w-8 text-amber-500" />}
        title="Analytics unavailable"
        description="The analytics endpoint could not be reached."
        action={<Button onClick={() => query.refetch()}><RefreshCw className="h-4 w-4" /> Retry</Button>}
      />
    );
  }

  const data = query.data;
  const successRate = data.total_requests ? Math.round(((data.total_requests - data.failed_requests) / data.total_requests) * 100) : 100;
  const feedbackData = [
    { name: "Positive", value: data.feedback.positive, color: "#10b981" },
    { name: "Negative", value: data.feedback.negative, color: "#f43f5e" },
  ];
  const totalTokens = data.prompt_tokens + data.completion_tokens;

  return (
    <div className="animate-fade-up">
      <PageHeader
        title="Analytics"
        description={`Retrieval and generation telemetry for ${workspace?.name ?? "this workspace"}. Values come from persisted usage records, not estimates.`}
        actions={
          <div className="flex items-center gap-1 rounded-lg border border-border bg-card p-1">
            {RANGES.map((range) => (
              <button
                key={range}
                type="button"
                onClick={() => setDays(range)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${days === range ? "bg-indigo-50 text-indigo-700" : "text-muted-foreground hover:bg-muted"}`}
              >
                {range}d
              </button>
            ))}
            <Button size="icon" variant="ghost" className="h-7 w-7" onClick={() => query.refetch()} aria-label="Refresh analytics">
              <RefreshCw className={`h-3.5 w-3.5 ${query.isFetching ? "animate-spin" : ""}`} />
            </Button>
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MiniStat label="Requests" value={String(data.total_requests)} hint={`${data.failed_requests} failed · ${successRate}% success`} icon={<Activity className="h-4 w-4" />} />
        <MiniStat label="Avg latency" value={`${Math.round(data.latency.avg_ms)} ms`} hint={`p95 ${Math.round(data.latency.p95_ms)} ms · ${data.latency.count} samples`} icon={<Timer className="h-4 w-4" />} />
        <MiniStat label="Tokens" value={totalTokens.toLocaleString()} hint={`${data.prompt_tokens.toLocaleString()} prompt · ${data.completion_tokens.toLocaleString()} completion`} icon={<Zap className="h-4 w-4" />} />
        <MiniStat label="Storage" value={formatBytes(data.storage_bytes)} hint={`${data.processing.indexed ?? 0} indexed documents`} icon={<Database className="h-4 w-4" />} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Requests over time</h2>
              <p className="text-xs text-muted-foreground">Successful and failed provider calls per day</p>
            </div>
            <Badge variant="primary">{days} days</Badge>
          </CardHeader>
          <CardContent>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.daily_requests} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="requests" name="Requests" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="failures" name="Failures" fill="#f43f5e" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold">Feedback</h2>
            <p className="text-xs text-muted-foreground">Explicit ratings on assistant messages</p>
          </CardHeader>
          <CardContent>
            {data.feedback.total ? (
              <>
                <div className="h-48">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={feedbackData} dataKey="value" nameKey="name" innerRadius={45} outerRadius={70} paddingAngle={3}>
                        {feedbackData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
                      </Pie>
                      <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-2 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between"><span className="flex items-center gap-1.5 text-emerald-600"><ThumbsUp className="h-3.5 w-3.5" /> Positive</span><span className="font-semibold">{data.feedback.positive}</span></div>
                  <div className="flex items-center justify-between"><span className="flex items-center gap-1.5 text-red-600"><ThumbsDown className="h-3.5 w-3.5" /> Negative</span><span className="font-semibold">{data.feedback.negative}</span></div>
                  <div className="flex items-center justify-between border-t border-border pt-1.5 text-muted-foreground"><span>Total ratings</span><span>{data.feedback.total}</span></div>
                </div>
              </>
            ) : (
              <div className="flex h-56 flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                <ThumbsUp className="h-7 w-7 text-slate-300" />
                No feedback recorded yet. Rate an answer in chat.
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold">Latency breakdown</h2>
            <p className="text-xs text-muted-foreground">Retrieval versus generation time</p>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 sm:grid-cols-3">
              {[
                { label: "Total", value: data.latency, icon: <Clock className="h-4 w-4" /> },
                { label: "Retrieval", value: data.retrieval_latency, icon: <Database className="h-4 w-4" /> },
                { label: "Generation", value: data.generation_latency, icon: <Zap className="h-4 w-4" /> },
              ].map((item) => (
                <div key={item.label} className="rounded-xl border border-border bg-muted/20 p-3">
                  <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wide text-muted-foreground">{item.icon}{item.label}</div>
                  <p className="mt-1 text-xl font-bold">{Math.round(item.value.avg_ms)} ms</p>
                  <p className="text-[10px] text-muted-foreground">avg · p95 {Math.round(item.value.p95_ms)} ms</p>
                  <p className="text-[10px] text-muted-foreground">{item.value.count} samples</p>
                </div>
              ))}
            </div>
            <div className="mt-3 h-32">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={[
                  { name: "retrieval", ms: data.retrieval_latency.avg_ms },
                  { name: "generation", ms: data.generation_latency.avg_ms },
                  { name: "total", ms: data.latency.avg_ms },
                ]} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#64748b" }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fontSize: 10, fill: "#64748b" }} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
                  <Line type="monotone" dataKey="ms" stroke="#4f46e5" strokeWidth={2} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold">Usage by feature</h2>
            <p className="text-xs text-muted-foreground">Chat, summaries, comparisons and studio tools</p>
          </CardHeader>
          <CardContent>
            {data.usage_by_kind.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-[10px] uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="py-2 font-semibold">Feature</th>
                      <th className="py-2 font-semibold">Requests</th>
                      <th className="py-2 font-semibold">Tokens</th>
                      <th className="py-2 font-semibold">Avg latency</th>
                      <th className="py-2 font-semibold">Failures</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.usage_by_kind.map((item) => (
                      <tr key={item.kind}>
                        <td className="py-2 font-medium">{titleCase(item.kind)}</td>
                        <td className="py-2">{item.requests}</td>
                        <td className="py-2">{(item.prompt_tokens + item.completion_tokens).toLocaleString()}</td>
                        <td className="py-2">{Math.round(item.avg_latency_ms)} ms</td>
                        <td className={`py-2 ${item.failures ? "font-semibold text-red-600" : ""}`}>{item.failures}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-xs text-muted-foreground">No usage recorded in this range.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <h2 className="text-sm font-semibold">Processing pipeline</h2>
          <p className="text-xs text-muted-foreground">Document status counts in this workspace</p>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {Object.entries(data.processing).map(([status, count]) => (
            <div key={status} className="flex items-center gap-2 rounded-lg border border-border bg-muted/20 px-3 py-2 text-xs">
              <span className="capitalize text-muted-foreground">{status.replace(/_/g, " ")}</span>
              <span className="font-bold">{count}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
