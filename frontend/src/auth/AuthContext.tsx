import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api } from "../lib/api";
import type { Organization, OrganizationMembership, User } from "../types";

interface AuthContextValue {
  user: User | null;
  workspaces: OrganizationMembership[];
  organization: Organization | null;
  organizationId: string | null;
  loading: boolean;
  error: string | null;
  lightMode: boolean;
  toggleTheme: () => void;
  login: (email: string, password: string) => Promise<void>;
  register: (fullName: string, email: string, password: string, avatarId?: string) => Promise<void>;
  updateProfile: (payload: { full_name?: string; avatar_id?: string }) => Promise<void>;
  setActiveOrganization: (id: string) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const TOKEN_KEY = "documind.token";
const ORGANIZATION_KEY = "documind.organizationId";
const THEME_KEY = "documind.theme";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [workspaces, setWorkspaces] = useState<OrganizationMembership[]>([]);
  const [organizationId, setOrganizationId] = useState<string | null>(
    () => localStorage.getItem(ORGANIZATION_KEY),
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lightMode, setLightMode] = useState<boolean>(
    () => localStorage.getItem(THEME_KEY) === "light",
  );

  useEffect(() => {
    document.documentElement.dataset.theme = lightMode ? "light" : "dark";
  }, [lightMode]);

  useEffect(() => {
    const observer = new MutationObserver(() => {
      setLightMode(document.documentElement.dataset.theme === "light");
    });
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => observer.disconnect();
  }, []);

  const toggleTheme = useCallback(() => {
    const next = document.documentElement.dataset.theme !== "light";
    setLightMode(next);
    localStorage.setItem(THEME_KEY, next ? "light" : "dark");
    document.documentElement.dataset.theme = next ? "light" : "dark";
  }, []);

  const loadWorkspaces = useCallback(async (currentUser: User) => {
    let memberships = await api.organizations();
    if (memberships.length === 0) {
      const workspace = await api.createOrganization(`${currentUser.full_name}'s workspace`);
      memberships = [{ organization: workspace, role: "owner" }];
    }
    setWorkspaces(memberships);
    const savedId = localStorage.getItem(ORGANIZATION_KEY);
    const selected =
      memberships.find(({ organization }) => organization.id === savedId)?.organization ??
      memberships[0].organization;
    localStorage.setItem(ORGANIZATION_KEY, selected.id);
    setOrganizationId(selected.id);
  }, []);

  const startSession = useCallback(
    async (email: string, password: string) => {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(ORGANIZATION_KEY);
      setOrganizationId(null);
      setWorkspaces([]);
      const token = await api.login({ email: email.trim().toLowerCase(), password });
      localStorage.setItem(TOKEN_KEY, token.access_token);
      const currentUser = await api.me();
      await loadWorkspaces(currentUser);
      setUser(currentUser);
      setError(null);
    },
    [loadWorkspaces],
  );

  useEffect(() => {
    const restore = async () => {
      const token = localStorage.getItem(TOKEN_KEY);
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const currentUser = await api.me();
        setUser(currentUser);
        await loadWorkspaces(currentUser);
      } catch {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(ORGANIZATION_KEY);
        setUser(null);
        setOrganizationId(null);
      } finally {
        setLoading(false);
      }
    };
    void restore();
  }, [loadWorkspaces]);

  const login = useCallback(
    async (email: string, password: string) => {
      try {
        await startSession(email, password);
      } catch (cause) {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(ORGANIZATION_KEY);
        setUser(null);
        setWorkspaces([]);
        setOrganizationId(null);
        throw cause;
      }
    },
    [startSession],
  );

  const register = useCallback(
    async (fullName: string, email: string, password: string, avatarId?: string) => {
      const normalizedEmail = email.trim().toLowerCase();
      try {
        await api.register({
          full_name: fullName.trim(),
          email: normalizedEmail,
          password,
          avatar_id: avatarId,
        });
        await startSession(normalizedEmail, password);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Could not create your account.");
        throw cause;
      }
    },
    [startSession],
  );

  const updateProfile = useCallback(
    async (payload: { full_name?: string; avatar_id?: string }) => {
      if (!user) throw new Error("You must be signed in to update your profile.");
      const previousUser = user;
      setUser({ ...user, ...payload });
      try {
        const updatedUser = await api.updateProfile(payload);
        setUser(updatedUser);
      } catch (cause) {
        setUser(previousUser);
        throw cause;
      }
    },
    [user],
  );

  const setActiveOrganization = useCallback((id: string) => {
    localStorage.setItem(ORGANIZATION_KEY, id);
    setOrganizationId(id);
  }, []);

  const logout = useCallback(async () => {
    try {
      if (localStorage.getItem(TOKEN_KEY)) await api.logout();
    } finally {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(ORGANIZATION_KEY);
      setUser(null);
      setWorkspaces([]);
      setOrganizationId(null);
    }
  }, []);

  const organization =
    workspaces.find(({ organization: item }) => item.id === organizationId)?.organization ?? null;
  const value = useMemo(
    () => ({
      user,
      workspaces,
      organization,
      organizationId,
      loading,
      error,
      lightMode,
      toggleTheme,
      login,
      register,
      updateProfile,
      setActiveOrganization,
      logout,
    }),
    [
      user,
      workspaces,
      organization,
      organizationId,
      loading,
      error,
      lightMode,
      toggleTheme,
      login,
      register,
      updateProfile,
      setActiveOrganization,
      logout,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}