"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  KeyRound,
  LogOut,
  Monitor,
  Plus,
  RefreshCw,
  Shield,
  Trash2,
  UserRound,
  Users,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { Member, Session, User, Workspace } from "@/lib/types";
import { useAuth, useWorkspace } from "@/components/providers";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Tabs } from "@/components/ui/tabs";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useToast } from "@/components/ui/toast";
import { formatDate, initials, relativeTime, titleCase } from "@/lib/utils";

export default function SettingsPage() {
  const { user, refreshUser, logout } = useAuth();
  const { workspace, workspaceId, refreshWorkspaces } = useWorkspace();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [tab, setTab] = React.useState("profile");

  const [fullName, setFullName] = React.useState(user?.full_name ?? "");
  const [avatarUrl, setAvatarUrl] = React.useState(user?.avatar_url ?? "");
  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");

  const [workspaceName, setWorkspaceName] = React.useState(workspace?.name ?? "");
  const [workspaceDescription, setWorkspaceDescription] = React.useState(workspace?.description ?? "");
  const [inviteEmail, setInviteEmail] = React.useState("");
  const [inviteRole, setInviteRole] = React.useState("editor");
  const [newWorkspaceName, setNewWorkspaceName] = React.useState("");

  React.useEffect(() => {
    setFullName(user?.full_name ?? "");
    setAvatarUrl(user?.avatar_url ?? "");
  }, [user]);

  React.useEffect(() => {
    setWorkspaceName(workspace?.name ?? "");
    setWorkspaceDescription(workspace?.description ?? "");
  }, [workspace]);

  const sessions = useQuery({
    queryKey: ["sessions"],
    queryFn: () => api<Session[]>("/users/me/sessions"),
    enabled: tab === "security",
  });

  const members = useQuery({
    queryKey: ["members", workspaceId],
    queryFn: () => api<Member[]>(`/workspaces/${workspaceId}/members`),
    enabled: Boolean(workspaceId) && tab === "workspace",
  });

  const updateProfile = useMutation({
    mutationFn: () => api<User>("/users/me", { method: "PATCH", body: { full_name: fullName.trim(), avatar_url: avatarUrl.trim() || null } }),
    onSuccess: async () => {
      await refreshUser();
      toast({ title: "Profile updated", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Update failed", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const changePassword = useMutation({
    mutationFn: () =>
      api("/users/me/password", {
        method: "POST",
        body: { current_password: currentPassword, new_password: newPassword },
      }),
    onSuccess: () => {
      setCurrentPassword("");
      setNewPassword("");
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      toast({ title: "Password changed", description: "Other sessions were revoked.", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Password change failed", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const revokeSession = useMutation({
    mutationFn: (id: string) => api(`/users/me/sessions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      toast({ title: "Session revoked", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Could not revoke session", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const revokeAll = useMutation({
    mutationFn: () => api("/users/me/sessions", { method: "DELETE" }),
    onSuccess: async () => {
      toast({ title: "All sessions revoked", description: "Please sign in again.", variant: "success" });
      await logout();
    },
    onError: (error) =>
      toast({ title: "Could not revoke sessions", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const updateWorkspace = useMutation({
    mutationFn: () =>
      api<Workspace>(`/workspaces/${workspaceId}`, {
        method: "PATCH",
        body: { name: workspaceName.trim(), description: workspaceDescription.trim() },
      }),
    onSuccess: async () => {
      await refreshWorkspaces();
      toast({ title: "Workspace updated", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Update failed", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const createWorkspace = useMutation({
    mutationFn: () => api<Workspace>("/workspaces", { method: "POST", body: { name: newWorkspaceName.trim(), description: "" } }),
    onSuccess: async () => {
      setNewWorkspaceName("");
      await refreshWorkspaces();
      toast({ title: "Workspace created", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Could not create workspace", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const inviteMember = useMutation({
    mutationFn: () =>
      api<Member>(`/workspaces/${workspaceId}/members`, {
        method: "POST",
        body: { email: inviteEmail.trim().toLowerCase(), role: inviteRole },
      }),
    onSuccess: () => {
      setInviteEmail("");
      void queryClient.invalidateQueries({ queryKey: ["members", workspaceId] });
      toast({ title: "Member invited", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Invite failed", description: error instanceof ApiError ? error.message : "The email may not belong to a registered user.", variant: "error" }),
  });

  const updateMember = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      api<Member>(`/workspaces/${workspaceId}/members/${id}`, { method: "PATCH", body: { role } }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["members", workspaceId] });
      toast({ title: "Member updated", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Update failed", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  const removeMember = useMutation({
    mutationFn: (id: string) => api(`/workspaces/${workspaceId}/members/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["members", workspaceId] });
      toast({ title: "Member removed", variant: "success" });
    },
    onError: (error) =>
      toast({ title: "Remove failed", description: error instanceof ApiError ? error.message : "Try again.", variant: "error" }),
  });

  if (!user) return null;

  const tabs = [
    { value: "profile", label: "Profile", icon: <UserRound className="h-3.5 w-3.5" /> },
    { value: "security", label: "Security", icon: <KeyRound className="h-3.5 w-3.5" /> },
    { value: "workspace", label: "Workspace", icon: <Users className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="animate-fade-up">
      <PageHeader title="Settings" description="Manage your profile, active sessions and workspace membership." />

      <Tabs tabs={tabs} value={tab} onValueChange={setTab} className="mb-4" />

      {tab === "profile" ? (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Profile</h2><p className="text-xs text-muted-foreground">Displayed across your workspaces.</p></CardHeader>
            <CardContent className="space-y-3">
              <div>
                <label htmlFor="full-name" className="mb-1.5 block text-xs font-semibold text-muted-foreground">Full name</label>
                <Input id="full-name" value={fullName} onChange={(event) => setFullName(event.target.value)} />
              </div>
              <div>
                <label htmlFor="avatar-url" className="mb-1.5 block text-xs font-semibold text-muted-foreground">Avatar URL (optional)</label>
                <Input id="avatar-url" value={avatarUrl} onChange={(event) => setAvatarUrl(event.target.value)} placeholder="https://…" />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-muted-foreground">Email</label>
                <Input value={user.email} disabled />
                <p className="mt-1 text-[11px] text-muted-foreground">Email changes require verification and are not editable here.</p>
              </div>
              <div className="flex justify-end">
                <Button loading={updateProfile.isPending} onClick={() => updateProfile.mutate()}>Save profile</Button>
              </div>
            </CardContent>
          </Card>

          <div className="space-y-4">
            <Card>
              <CardContent className="flex items-center gap-3 p-5">
                <span className="grid h-14 w-14 place-items-center rounded-2xl bg-indigo-600 text-lg font-bold text-white">{initials(user.full_name)}</span>
                <div className="min-w-0">
                  <p className="truncate font-semibold">{user.full_name}</p>
                  <p className="truncate text-xs text-muted-foreground">{user.email}</p>
                  <div className="mt-1 flex flex-wrap gap-1">
                    <Badge variant={user.role === "admin" ? "warning" : "outline"}>{user.role}</Badge>
                    <Badge variant={user.is_verified ? "success" : "default"}>{user.is_verified ? "verified" : "unverified"}</Badge>
                  </div>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><h2 className="text-sm font-semibold">Account</h2></CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex justify-between"><span className="text-muted-foreground">Member since</span><span className="font-medium">{formatDate(user.created_at)}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Last login</span><span className="font-medium">{relativeTime(user.last_login_at)}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Storage quota</span><span className="font-medium">{user.storage_quota_mb} MB</span></div>
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}

      {tab === "security" ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader><h2 className="text-sm font-semibold">Change password</h2><p className="text-xs text-muted-foreground">Revokes all other refresh sessions.</p></CardHeader>
            <CardContent className="space-y-3">
              <div>
                <label htmlFor="current-password" className="mb-1.5 block text-xs font-semibold text-muted-foreground">Current password</label>
                <Input id="current-password" type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} />
              </div>
              <div>
                <label htmlFor="new-password" className="mb-1.5 block text-xs font-semibold text-muted-foreground">New password</label>
                <Input id="new-password" type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} />
                <p className="mt-1 text-[11px] text-muted-foreground">At least 10 characters with upper, lower and a digit.</p>
              </div>
              <div className="flex justify-end">
                <Button loading={changePassword.isPending} disabled={!currentPassword || newPassword.length < 10} onClick={() => changePassword.mutate()}>
                  <KeyRound className="h-4 w-4" /> Update password
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <div><h2 className="text-sm font-semibold">Active sessions</h2><p className="text-xs text-muted-foreground">Refresh sessions tied to this account.</p></div>
              <Button size="sm" variant="outline" loading={revokeAll.isPending} onClick={() => revokeAll.mutate()}>
                <LogOut className="h-3.5 w-3.5" /> Revoke all
              </Button>
            </CardHeader>
            <CardContent>
              {sessions.isLoading ? (
                <div className="space-y-2">{Array.from({ length: 3 }).map((_, index) => <Skeleton key={index} className="h-12" />)}</div>
              ) : sessions.data?.length ? (
                <div className="space-y-2">
                  {sessions.data.map((session) => (
                    <div key={session.id} className="flex items-start gap-2 rounded-lg border border-border p-2.5 text-xs">
                      <Monitor className="mt-0.5 h-4 w-4 text-slate-400" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">{session.user_agent ?? "Unknown device"}</p>
                        <p className="text-[10px] text-muted-foreground">
                          {session.ip_address ?? "unknown IP"} · created {relativeTime(session.created_at)} · expires {formatDate(session.expires_at)}
                        </p>
                        {session.revoked_at ? <Badge variant="danger" className="mt-1">revoked</Badge> : <Badge variant="success" className="mt-1">active</Badge>}
                      </div>
                      {!session.revoked_at ? (
                        <button type="button" onClick={() => revokeSession.mutate(session.id)} className="rounded p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600" aria-label="Revoke session">
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      ) : null}
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState icon={<Shield className="h-7 w-7" />} title="No sessions" className="py-6" />
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {tab === "workspace" ? (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <div className="space-y-4">
            <Card>
              <CardHeader><h2 className="text-sm font-semibold">Current workspace</h2></CardHeader>
              <CardContent className="space-y-3">
                <div>
                  <label htmlFor="workspace-name" className="mb-1.5 block text-xs font-semibold text-muted-foreground">Name</label>
                  <Input id="workspace-name" value={workspaceName} onChange={(event) => setWorkspaceName(event.target.value)} disabled={workspace?.role === "viewer"} />
                </div>
                <div>
                  <label htmlFor="workspace-description" className="mb-1.5 block text-xs font-semibold text-muted-foreground">Description</label>
                  <Textarea id="workspace-description" value={workspaceDescription} onChange={(event) => setWorkspaceDescription(event.target.value)} rows={3} disabled={workspace?.role === "viewer"} />
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">Your role</span>
                  <Badge variant="primary">{workspace?.role ?? "member"}</Badge>
                </div>
                <Button className="w-full" loading={updateWorkspace.isPending} disabled={workspace?.role === "viewer"} onClick={() => updateWorkspace.mutate()}>
                  Save workspace
                </Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><h2 className="text-sm font-semibold">Create workspace</h2></CardHeader>
              <CardContent className="space-y-2">
                <Input value={newWorkspaceName} onChange={(event) => setNewWorkspaceName(event.target.value)} placeholder="Research team" />
                <Button variant="outline" className="w-full" loading={createWorkspace.isPending} disabled={!newWorkspaceName.trim()} onClick={() => createWorkspace.mutate()}>
                  <Plus className="h-4 w-4" /> Create
                </Button>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <div><h2 className="text-sm font-semibold">Members</h2><p className="text-xs text-muted-foreground">Editors can upload and generate; viewers can read and ask.</p></div>
              <Button size="icon" variant="outline" onClick={() => queryClient.invalidateQueries({ queryKey: ["members", workspaceId] })} aria-label="Refresh members">
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
            </CardHeader>
            <CardContent>
              <div className="mb-3 flex flex-col gap-2 sm:flex-row">
                <Input value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} placeholder="teammate@company.com" className="flex-1" />
                <Select value={inviteRole} onChange={(event) => setInviteRole(event.target.value)} className="sm:w-32">
                  <option value="editor">Editor</option>
                  <option value="viewer">Viewer</option>
                </Select>
                <Button loading={inviteMember.isPending} disabled={!inviteEmail.trim()} onClick={() => inviteMember.mutate()}>
                  <Plus className="h-4 w-4" /> Invite
                </Button>
              </div>
              <p className="mb-3 text-[11px] text-muted-foreground">
                Only registered accounts can be added. The recipient receives access immediately in this deployment.
              </p>
              {members.isLoading ? (
                <div className="space-y-2">{Array.from({ length: 3 }).map((_, index) => <Skeleton key={index} className="h-12" />)}</div>
              ) : members.data?.length ? (
                <div className="space-y-2">
                  {members.data.map((member) => (
                    <div key={member.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2.5 text-xs">
                      <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-100 text-[10px] font-bold text-slate-600">{initials(member.full_name)}</span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">{member.full_name}</p>
                        <p className="truncate text-[10px] text-muted-foreground">{member.email}</p>
                      </div>
                      <Select
                        value={member.role}
                        className="h-8 w-28 text-[11px]"
                        disabled={member.user_id === workspace?.owner_id}
                        onChange={(event) => updateMember.mutate({ id: member.id, role: event.target.value })}
                      >
                        <option value="editor">editor</option>
                        <option value="viewer">viewer</option>
                        <option value="owner" disabled>owner</option>
                      </Select>
                      <button
                        type="button"
                        disabled={member.user_id === workspace?.owner_id}
                        onClick={() => removeMember.mutate(member.id)}
                        className="rounded p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600 disabled:opacity-30"
                        aria-label="Remove member"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState icon={<Users className="h-7 w-7" />} title="No members" className="py-6" />
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      <div className="mt-6 flex items-center gap-2 rounded-xl border border-border bg-card px-4 py-3 text-xs text-muted-foreground">
        <CheckCircle2 className="h-4 w-4 text-emerald-500" />
        Security settings are enforced server-side. Access tokens remain in memory and refresh cookies are rotated on every use.
      </div>
    </div>
  );
}
