import { Navigate, Route, Routes, useParams } from "react-router-dom";

import { RequireAuth } from "@/auth/guard";
import { AppShell } from "@/components/shell/AppShell";
import { AdminSettingsPage } from "@/pages/AdminSettingsPage";
import { GlossaryPage } from "@/pages/GlossaryPage";
import { HomePage } from "@/pages/HomePage";
import { JobDetailPage } from "@/pages/JobDetailPage";
import { LlmPage } from "@/pages/LlmPage";
import { LibrariesPage } from "@/pages/LibrariesPage";
import { LibraryDetailPage } from "@/pages/LibraryDetailPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { NovelPage } from "@/pages/NovelPage";
import { NovelsPage } from "@/pages/NovelsPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { ReaderPage } from "@/pages/ReaderPage";
import { RequestsPage } from "@/pages/RequestsPage";
import { SourceCodePage } from "@/pages/SourceCodePage";
import { SourcesPage } from "@/pages/SourcesPage";

function SourceRedirect() {
  const { domain = "" } = useParams<{ domain: string }>();
  return <Navigate to={`/sources?open=${encodeURIComponent(domain)}`} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/read" element={<Navigate to="/novels" replace />} />
      <Route
        path="/read/:novelId"
        element={
          <RequireAuth>
            <ReaderPage />
          </RequireAuth>
        }
      />
      <Route
        path="/read/:novelId/:serial"
        element={
          <RequireAuth>
            <ReaderPage />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="requests" element={<RequestsPage />} />
        <Route path="jobs" element={<Navigate to="/requests" replace />} />
        <Route path="history" element={<Navigate to="/novels" replace />} />
        <Route path="job/:jobId" element={<JobDetailPage />} />
        <Route path="novels" element={<NovelsPage />} />
        <Route path="novel/:novelId" element={<NovelPage />} />
        <Route path="novel/:novelId/glossary" element={<GlossaryPage />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="source/:domain" element={<SourceRedirect />} />
        <Route path="source/:domain/code" element={<SourceCodePage />} />
        <Route path="admin" element={<Navigate to="/admin/settings" replace />} />
        <Route path="admin/settings" element={<AdminSettingsPage />} />
        <Route path="admin/llm" element={<LlmPage />} />
        <Route path="admin/translator" element={<Navigate to="/admin/llm" replace />} />
        <Route path="libraries" element={<LibrariesPage />} />
        <Route path="library/:libraryId" element={<LibraryDetailPage />} />
        <Route path="volume/:volumeId" element={<Navigate to="/novels" replace />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
