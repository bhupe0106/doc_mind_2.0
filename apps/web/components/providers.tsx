"use client";

import * as React from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api, refreshAccessToken, setAccessToken } from "@/lib/api";
import type { TokenResponse, User, Workspace } from "@/lib/types";
import { ToastProvider } from "@/components/ui/toast";

/* ------------------------------------------------------------------ auth */

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (email: string, password: string, fullName: string) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  setUser: React.Dispatch<React.SetStateAction<User | null>>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

// One bootstrap per page load. React StrictMode (dev) mounts effects twice;
// without this, two concurrent refreshes would reuse a single rotating cookie
// and trip server-side reuse detection, revoking the token family.
let bootstrapPromise: Promise<User | null> | null = null;

function bootstrapSession(): Promise<User | null> {
  if (!bootstrapPromise) {
    bootstrapPromise = (async () => {
      try {
        const token = await refreshAccessToken();
        if (!token) return null;
        return await api<User>("/auth/me", { retryOnUnauthorized: false });
      } catch {
        return null;
      }
    })();
  }
  return bootstrapPromise;
}

export function useAuth(): AuthContextValue {
  const context = React.useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside <AuthProvider>");
  return context;
}

function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<User | null>(null);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      const me = await bootstrapSession();
      if (!cancelled) {
        setUser(me);
        setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  React.useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      setAccessToken(null);
    };
    window.addEventListener("docmind:unauthorized", onUnauthorized);
    return () => window.removeEventListener("docmind:unauthorized", onUnauthorized);
  }, []);

  const login = React.useCallback(async (email: string, password: string) => {
    const result = await api<TokenResponse>("/auth/login", {
      method: "POST",
      body: { email, password },
      retryOnUnauthorized: false,
    });
    setAccessToken(result.access_token);
    setUser(result.user);
    return result.user;
  }, []);

  const register = React.useCallback(
    async (email: string, password: string, fullName: string) => {
      const result = await api<TokenResponse>("/auth/register", {
        method: "POST",
        body: { email, password, full_name: fullName },
        retryOnUnauthorized: false,
      });
      setAccessToken(result.access_token);
      setUser(result.user);
      return result.user;
    },
    [],
  );

  const logout = React.useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      // The local session is cleared even if the server is unreachable.
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const refreshUser = React.useCallback(async () => {
    const me = await api<User>("/auth/me");
    setUser(me);
  }, []);

  const value = React.useMemo(
    () => ({ user, loading, login, register, logout, refreshUser, setUser }),
    [user, loading, login, register, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/* ------------------------------------------------------------- workspace */

interface WorkspaceContextValue {
  workspaces: Workspace[];
  workspace: Workspace | null;
  workspaceId: string | null;
  setWorkspaceId: (id: string) => void;
  loading: boolean;
  refreshWorkspaces: () => Promise<void>;
}

const WorkspaceContext = React.createContext<WorkspaceContextValue | null>(null);

export function useWorkspace(): WorkspaceContextValue {
  const context = React.useContext(WorkspaceContext);
  if (!context) throw new Error("useWorkspace must be used inside <WorkspaceProvider>");
  return context;
}

function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [workspaceId, setWorkspaceIdState] = React.useState<string | null>(null);

  const query = useQuery({
    queryKey: ["workspaces", user?.id],
    queryFn: () => api<Workspace[]>("/workspaces"),
    enabled: Boolean(user),
    staleTime: 20_000,
  });

  const workspaces = React.useMemo(() => query.data ?? [], [query.data]);

  React.useEffect(() => {
    if (!workspaces.length) return;
    const stored = typeof window !== "undefined" ? window.localStorage.getItem("docmind.workspace") : null;
    const candidate =
      (workspaceId && workspaces.some((item) => item.id === workspaceId) ? workspaceId : null) ??
      (stored && workspaces.some((item) => item.id === stored) ? stored : null) ??
      workspaces.find((item) => item.is_personal)?.id ??
      workspaces[0]?.id ??
      null;
    if (candidate && candidate !== workspaceId) setWorkspaceIdState(candidate);
  }, [workspaces, workspaceId]);

  const setWorkspaceId = React.useCallback((id: string) => {
    setWorkspaceIdState(id);
    if (typeof window !== "undefined") window.localStorage.setItem("docmind.workspace", id);
  }, []);

  const refreshWorkspaces = React.useCallback(async () => {
    await query.refetch();
  }, [query]);

  const workspace = workspaces.find((item) => item.id === workspaceId) ?? null;

  const value = React.useMemo(
    () => ({
      workspaces,
      workspace,
      workspaceId: workspace?.id ?? null,
      setWorkspaceId,
      loading: query.isLoading,
      refreshWorkspaces,
    }),
    [workspaces, workspace, setWorkspaceId, query.isLoading, refreshWorkspaces],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

/* ------------------------------------------------------------- providers */

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: 1,
            refetchOnWindowFocus: false,
            staleTime: 15_000,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <WorkspaceProvider>{children}</WorkspaceProvider>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
