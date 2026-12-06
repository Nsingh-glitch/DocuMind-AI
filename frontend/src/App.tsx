import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { CursorGlow } from "./components/CursorGlow";
import { PublicPageLayout } from "./components/PublicPageLayout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthPage } from "./pages/AuthPage";
import { ChatPage } from "./pages/ChatPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { ExtractPage } from "./pages/ExtractPage";
import { HelpPage } from "./pages/HelpPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { KnowledgeBasesPage } from "./pages/KnowledgeBasesPage";
import { AboutPage } from "./pages/legal/AboutPage";
import { ContactPage } from "./pages/legal/ContactPage";
import { PrivacyPage } from "./pages/legal/PrivacyPage";
import { RefundPolicyPage } from "./pages/legal/RefundPolicyPage";
import { TermsPage } from "./pages/legal/TermsPage";

export function App() {
  return (
    <>
      <CursorGlow />
      <Routes>
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/register" element={<AuthPage mode="register" />} />
        <Route element={<PublicPageLayout />}>
          <Route path="/help" element={<HelpPage />} />
          <Route path="/faq" element={<HelpPage initialTab="faq" />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/refund-policy" element={<RefundPolicyPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="/about" element={<AboutPage />} />
        </Route>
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
