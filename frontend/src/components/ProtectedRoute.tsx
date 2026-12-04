import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export function ProtectedRoute() {
  const { user, organizationId, loading } = useAuth();
  if (loading) {
    return <div className="auth-loading"><span className="spinner" /> Preparing your workspace…</div>;
  }
  return user && organizationId ? <Outlet /> : <Navigate to="/login" replace />;
}
