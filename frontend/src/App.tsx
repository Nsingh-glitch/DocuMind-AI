import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { CursorGlow } from "./components/CursorGlow";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthPage } from "./pages/AuthPage";
import { ChatPage } from "./pages/ChatPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { ExtractPage } from "./pages/ExtractPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { KnowledgeBasesPage } from "./pages/KnowledgeBasesPage";

export function App() {
  return (
    <>
      <CursorGlow />
      <Routes>
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/register" element={<AuthPage mode="register" />} />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="/knowledge-bases" element={<KnowledgeBasesPage />} />
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/extract" element={<ExtractPage />} />
            <Route path="/integrations" element={<IntegrationsPage />} />
            <Route path="/chat" element={<ChatPage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
