"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Database,
  HardDrive,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  ShieldAlert,
  Users,
} from "lucide-react";
import { api, ApiError, formatBytes } from "@/lib/api";
import type { AdminStats, AdminUser, AuditLog, Job, Page } from "@/lib/types";
import { useAuth } from "@/components/providers";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Tabs } from "@/components/ui/tabs";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { formatDate, relativeTime, titleCase } from "@/lib/utils";

export default function AdminPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [tab, setTab] = React.useState("overview");
  const [search, setSearch] = React.useState("");
  const deferredSearch = React.useDeferredValue(search);
  const [jobStatus, setJobStatus] = React.useState("");
  const [auditPage, setAuditPage] = React.useState(1);

  const isAdmin = user?.role === "admin";

  const stats = useQuery({
    queryKey: ["admin-stats"],
    queryFn: () => api<AdminStats>("/admin/stats"),
    enabled: isAdmin,
  });

  const users = useQuery({
    queryKey: ["admin-users", deferredSearch],
    queryFn: () => api<Page<AdminUser>>(`/admin/users?page_size=50${deferredSearch ? `&search=${encodeURIComponent(deferredSearch)}` : ""}`),
    enabled: isAdmin && tab === "users",
  });

  const jobs = useQuery({
    queryKey: ["admin-jobs", jobStatus],
    queryFn: () => api<Job[]>(`/admin/jobs?limit=100${jobStatus ? `&status=${jobStatus}` : ""}`),
    enabled: isAdmin && tab === "jobs",
    refetchInterval: 10_000,
  });

  const audit = useQuery({
    queryKey: ["admin-audit", auditPage],
    queryFn: () => api<Page<AuditLog>>(`/admin/audit-logs?page=${auditPage}&page_size=25`),
    enabled: isAdmin && tab === "audit",
  });

  const providers = useQuery({
    queryKey: ["admin-providers"],
    queryFn: () => api<Record<string, unknown>>("/admin/provider-health"),
    enabled: isAdmin && tab === "system",
  });

  const storage = useQuery({
    queryKey: ["admin-storage"],
    queryFn: () => api<Record<string, unknown>>("/admin/storage"),
    enabled: isAdmin && tab === "system",
  });

  const updateUser = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api<AdminUser>(`/admin/users/${id}`, { method: "PATCH", body }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-stats"] });
      toast({ title: "User updated", variant: "success" });
    },
    onError: (error) =>
      toast({
        title: "Update failed",
        description: error instanceof ApiError ? error.message : "The user could not be updated.",
        variant: "error",
      }),
  });

  const retryJob = useMutation({
    mutationFn: (jobId: string) => api(`/admin/jobs/${jobId}/retry`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-jobs"] });
      toast({ title: "Job queued", description: "The ingestion job will run again.", variant: "success" });
    },
    onError: (error) =>
      toast({
        title: "Retry failed",
        description: error instanceof ApiError ? error.message : "The job could not be retried.",
        variant: "error",
      }),
  });

  if (!isAdmin) {
    return (
      <EmptyState
        icon={<ShieldAlert className="h-9 w-9 text-red-500" />}
        title="Administrator access required"
        description="This console is restricted to users with the admin role."
      />
    );
  }

  const tabs = [
    { value: "overview", label: "Overview", icon: <Activity className="h-3.5 w-3.5" /> },
    { value: "users", label: "Users", icon: <Users className="h-3.5 w-3.5" /> },
    { value: "jobs", label: "Jobs", icon: <RotateCcw className="h-3.5 w-3.5" /> },
    { value: "audit", label: "Audit log", icon: <Shield className="h-3.5 w-3.5" /> },
    { value: "system", label: "System", icon: <Database className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="animate-fade-up">
      <PageHeader
        title="Admin console"
        description="Operational visibility across users, ingestion jobs, audit events and provider health."
        actions={
          <Button variant="outline" onClick={() => {
            void queryClient.invalidateQueries({ queryKey: ["admin-stats"] });
            void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
            void queryClient.invalidateQueries({ queryKey: ["admin-jobs"] });
            void queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
          }}>
            <RefreshCw className="h-4 w-4" /> Refresh all
          </Button>
        }
      />

      <Tabs tabs={tabs} value={tab} onValueChange={setTab} className="mb-4" />

      {tab === "overview" ? (
        stats.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-24" />)}</div>
        ) : stats.data ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {[
                { label: "Users", value: stats.data.total_users, hint: `${stats.data.active_users} active`, icon: <Users className="h-4 w-4" /> },
                { label: "Workspaces", value: stats.data.total_workspaces, hint: `${stats.data.total_documents} documents`, icon: <Database className="h-4 w-4" /> },
                { label: "Storage", value: formatBytes(stats.data.storage_bytes), hint: "across all documents", icon: <HardDrive className="h-4 w-4" /> },
                { label: "Requests (24h)", value: stats.data.requests_24h, hint: `${stats.data.failures_24h} failures`, icon: <Activity className="h-4 w-4" /> },
              ].map((item) => (
                <Card key={item.label}>
                  <CardContent className="flex items-start gap-3 p-4">
                    <span className="grid h-9 w-9 place-items-center rounded-lg bg-indigo-50 text-indigo-600">{item.icon}</span>
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground">{item.label}</p>
                      <p className="text-xl font-bold">{item.value}</p>
                      <p className="text-[10px] text-muted-foreground">{item.hint}</p>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>

            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader><h2 className="text-sm font-semibold">Pipeline backlog</h2></CardHeader>
                <CardContent className="grid grid-cols-2 gap-3">
                  <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
                    <p className="text-[10px] font-bold uppercase tracking-wide text-amber-700">Pending jobs</p>
                    <p className="text-2xl font-bold text-amber-800">{stats.data.pending_jobs}</p>
                  </div>
                  <div className="rounded-xl border border-red-200 bg-red-50 p-3">
                    <p className="text-[10px] font-bold uppercase tracking-wide text-red-700">Failed jobs</p>
                    <p className="text-2xl font-bold text-red-800">{stats.data.failed_jobs}</p>
                  </div>
                </CardContent>
              </Card>
              <Card>
                <CardHeader><h2 className="text-sm font-semibold">Operational notes</h2></CardHeader>
                <CardContent className="space-y-2 text-xs text-muted-foreground">
                  <p>• Admin endpoints require the <span className="font-mono">admin</span> role and are audit-logged.</p>
                  <p>• Retrying a failed job reuses the stored source file and preserves the document record.</p>
                  <p>• Provider health checks contact the configured LLM adapter without sending document content.</p>
                </CardContent>
              </Card>
            </div>
          </>
        ) : (
          <EmptyState title="Stats unavailable" description="The admin stats endpoint did not respond." />
        )
      ) : null}

      {tab === "users" ? (
        <Card>
          <CardHeader className="flex-row items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold">Users</h2>
              <p className="text-xs text-muted-foreground">Role and activation controls are applied immediately.</p>
            </div>
            <div className="relative w-60">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name or email" className="pl-9" />
            </div>
          </CardHeader>
          <CardContent>
            {users.isLoading ? (
              <div className="space-y-2">{Array.from({ length: 5 }).map((_, index) => <Skeleton key={index} className="h-12" />)}</div>
            ) : users.data?.items.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="text-[10px] uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="py-2 font-semibold">User</th>
                      <th className="py-2 font-semibold">Role</th>
                      <th className="py-2 font-semibold">Status</th>
                      <th className="py-2 font-semibold">Documents</th>
                      <th className="py-2 font-semibold">Joined</th>
                      <th className="py-2 text-right font-semibold">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {users.data.items.map((item) => (
                      <tr key={item.id}>
                        <td className="py-2.5">
                          <p className="font-medium">{item.full_name}</p>
                          <p className="text-[10px] text-muted-foreground">{item.email}</p>
                        </td>
                        <td className="py-2.5">
                          <Select
                            value={item.role}
                            className="h-8 w-24 text-[11px]"
                            onChange={(event) => updateUser.mutate({ id: item.id, body: { role: event.target.value } })}
                            disabled={item.id === user?.id}
                          >
                            <option value="user">user</option>
                            <option value="admin">admin</option>
                          </Select>
                        </td>
                        <td className="py-2.5">
                          <Badge variant={item.is_active ? "success" : "danger"}>{item.is_active ? "active" : "disabled"}</Badge>
                          {item.is_verified ? <Badge variant="outline" className="ml-1">verified</Badge> : null}
                        </td>
                        <td className="py-2.5">{item.document_count}</td>
                        <td className="py-2.5 text-muted-foreground">{formatDate(item.created_at)}</td>
                        <td className="py-2.5 text-right">
                          <Button
                            size="sm"
                            variant={item.is_active ? "outline" : "secondary"}
                            disabled={item.id === user?.id}
                            onClick={() => updateUser.mutate({ id: item.id, body: { is_active: !item.is_active } })}
                          >
                            {item.is_active ? "Disable" : "Enable"}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState icon={<Users className="h-7 w-7" />} title="No users match" className="py-8" />
            )}
          </CardContent>
        </Card>
      ) : null}

      {tab === "jobs" ? (
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Ingestion jobs</h2>
              <p className="text-xs text-muted-foreground">Most recent 100 jobs across all workspaces.</p>
            </div>
            <Select value={jobStatus} onChange={(event) => setJobStatus(event.target.value)} className="w-40 text-xs">
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="running">Running</option>
              <option value="succeeded">Succeeded</option>
              <option value="failed">Failed</option>
            </Select>
          </CardHeader>
          <CardContent>
            {jobs.isLoading ? (
              <div className="space-y-2">{Array.from({ length: 5 }).map((_, index) => <Skeleton key={index} className="h-12" />)}</div>
            ) : jobs.data?.length ? (
              <div className="space-y-2">
                {jobs.data.map((job) => (
                  <div key={job.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-3 text-xs">
                    <StatusBadge status={job.status} />
                    <span className="font-mono text-[10px]">{job.id.slice(0, 8)}</span>
                    <span className="text-muted-foreground">doc {job.document_id.slice(0, 8)}</span>
                    <span className="text-muted-foreground">attempt {job.attempts}</span>
                    {job.duration_ms != null ? <span className="text-muted-foreground">{Math.round(job.duration_ms)} ms</span> : null}
                    <span className="ml-auto text-muted-foreground">{relativeTime(job.created_at)}</span>
                    {job.status === "failed" ? (
                      <Button size="sm" variant="outline" loading={retryJob.isPending} onClick={() => retryJob.mutate(job.id)}>
                        <RotateCcw className="h-3 w-3" /> Retry
                      </Button>
                    ) : null}
                    {job.error ? <p className="w-full rounded bg-red-50 p-2 text-[10px] text-red-700">{job.error}</p> : null}
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState icon={<RotateCcw className="h-7 w-7" />} title="No jobs found" className="py-8" />
            )}
          </CardContent>
        </Card>
      ) : null}

      {tab === "audit" ? (
        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold">Audit log</h2>
            <p className="text-xs text-muted-foreground">Authentication, document and administrative events.</p>
          </CardHeader>
          <CardContent>
            {audit.isLoading ? (
              <div className="space-y-2">{Array.from({ length: 6 }).map((_, index) => <Skeleton key={index} className="h-10" />)}</div>
            ) : audit.data?.items.length ? (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] text-left text-xs">
                    <thead className="text-[10px] uppercase tracking-wide text-muted-foreground">
                      <tr>
                        <th className="py-2 font-semibold">Action</th>
                        <th className="py-2 font-semibold">Actor</th>
                        <th className="py-2 font-semibold">Target</th>
                        <th className="py-2 font-semibold">IP</th>
                        <th className="py-2 font-semibold">When</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {audit.data.items.map((entry) => (
                        <tr key={entry.id}>
                          <td className="py-2 font-mono text-[10px] font-semibold">{entry.action}</td>
                          <td className="py-2 text-muted-foreground">{entry.actor_email ?? "system"}</td>
                          <td className="py-2 text-muted-foreground">{entry.target_type ? `${entry.target_type}:${entry.target_id?.slice(0, 8)}` : "—"}</td>
                          <td className="py-2 font-mono text-[10px] text-muted-foreground">{entry.ip_address ?? "—"}</td>
                          <td className="py-2 text-muted-foreground">{relativeTime(entry.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
                  <span>{audit.data.total} events · page {audit.data.page} of {audit.data.pages}</span>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={auditPage <= 1} onClick={() => setAuditPage((value) => value - 1)}>Previous</Button>
                    <Button size="sm" variant="outline" disabled={auditPage >= audit.data.pages} onClick={() => setAuditPage((value) => value + 1)}>Next</Button>
                  </div>
                </div>
              </>
            ) : (
              <EmptyState icon={<Shield className="h-7 w-7" />} title="No audit events" className="py-8" />
            )}
          </CardContent>
        </Card>
      ) : null}

      {tab === "system" ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Provider health</h2></CardHeader>
            <CardContent>
              {providers.isLoading ? (
                <Skeleton className="h-32" />
              ) : providers.data ? (
                <dl className="space-y-2 text-xs">
                  {Object.entries(providers.data).map(([key, value]) => (
                    <div key={key} className="flex items-start justify-between gap-3">
                      <dt className="text-muted-foreground">{titleCase(key)}</dt>
                      <dd className="max-w-[60%] break-words text-right font-medium">
                        {typeof value === "object" ? JSON.stringify(value) : String(value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="text-xs text-muted-foreground">No provider health data.</p>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Storage breakdown</h2></CardHeader>
            <CardContent>
              {storage.isLoading ? (
                <Skeleton className="h-32" />
              ) : storage.data ? (
                <dl className="space-y-2 text-xs">
                  {Object.entries(storage.data).map(([key, value]) => (
                    <div key={key} className="flex items-start justify-between gap-3">
                      <dt className="text-muted-foreground">{titleCase(key)}</dt>
                      <dd className="max-w-[60%] break-words text-right font-medium">
                        {typeof value === "number" && key.toLowerCase().includes("byte") ? formatBytes(value) : typeof value === "object" ? JSON.stringify(value) : String(value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="text-xs text-muted-foreground">No storage data.</p>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
