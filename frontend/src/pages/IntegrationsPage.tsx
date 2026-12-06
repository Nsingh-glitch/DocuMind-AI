import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  ChevronDown,
  CircleCheck,
  Cloud,
  ExternalLink,
  FileText,
  HardDrive,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldCheck,
  Unplug,
  X,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { formatDate } from "../lib/format";
import { ErrorBanner, PageHeading } from "../components/Primitives";
import type { Document, GoogleDriveSyncResponse, NotionPage } from "../types";

type SyncResult = Awaited<ReturnType<typeof api.syncNotionPages>>;
type DriveSyncResult = GoogleDriveSyncResponse;

export function IntegrationsPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [showConnectModal, setShowConnectModal] = useState(false);
  const [connectMethod, setConnectMethod] = useState<"token" | "oauth">("token");
  const [integrationToken, setIntegrationToken] = useState("");
  const [knowledgeBaseId, setKnowledgeBaseId] = useState("");
  const [searchText, setSearchText] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<(string | null)[]>([]);
  const [selectedPageIds, setSelectedPageIds] = useState<string[]>([]);
  const [syncResult, setSyncResult] = useState<SyncResult | null>(null);
  const [driveSyncResult, setDriveSyncResult] = useState<DriveSyncResult | null>(null);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [pageError, setPageError] = useState("");

  const integrations = useQuery({
    queryKey: ["integrations"],
    queryFn: api.integrations,
  });
  const knowledgeBases = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: api.knowledgeBases,
  });
  const notion = integrations.data?.providers.find((provider) => provider.provider === "notion");
  const googleDrive = integrations.data?.providers.find(
    (provider) => provider.provider === "google_drive",
  );
  const connected = notion?.status === "connected";
  const driveConnected = googleDrive?.status === "connected";

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchText.trim());
      setNextCursor(null);
      setCursorHistory([]);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchText]);

  useEffect(() => {
    if (!knowledgeBaseId && knowledgeBases.data?.length) {
      setKnowledgeBaseId(knowledgeBases.data[0].id);
    }
  }, [knowledgeBaseId, knowledgeBases.data]);

  useEffect(() => {
    const connectedProvider = searchParams.get("connected");
    const callbackError = searchParams.get("error");
    if (connectedProvider === "notion") {
      setNotice("Notion workspace connected successfully.");
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setSearchParams({}, { replace: true });
    } else if (connectedProvider === "google_drive") {
      setNotice("Google Drive connected successfully.");
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setSearchParams({}, { replace: true });
    } else if (callbackError?.startsWith("notion_")) {
      setPageError("Notion authorization was not completed. You can connect with an Integration Token instead.");
      setSearchParams({}, { replace: true });
    } else if (callbackError?.startsWith("google_drive_")) {
      setPageError("Google Drive authorization was not completed. Check the OAuth configuration and try again.");
      setSearchParams({}, { replace: true });
    }
  }, [queryClient, searchParams, setSearchParams]);

  const driveDocuments = useQuery({
    queryKey: ["documents", knowledgeBaseId],
    queryFn: () => api.documents(knowledgeBaseId),
    enabled: Boolean(driveConnected && knowledgeBaseId),
  });
  const latestDriveDocuments =
    driveDocuments.data?.filter(
      (document) =>
        document.external_provider === "google_drive" && document.is_latest_version,
    ) ?? [];

  const pages = useQuery({
    queryKey: ["notion-pages", debouncedSearch, knowledgeBaseId, nextCursor],
    queryFn: () =>
      api.notionPages({
        query: debouncedSearch,
        startCursor: nextCursor,
        knowledgeBaseId,
      }),
    enabled: Boolean(connected && knowledgeBaseId),
    refetchInterval: (query) =>
      query.state.data?.pages.some(
        (page) => page.status === "uploaded" || page.status === "processing",
      )
        ? 3000
        : false,
  });

  const connectToken = useMutation({
    mutationFn: api.connectNotionToken,
    onSuccess: () => {
      setIntegrationToken("");
      setShowConnectModal(false);
      setNotice("Notion workspace connected successfully.");
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: (error) => setPageError(error.message),
  });
  const startOAuth = useMutation({
    mutationFn: api.startNotionOAuth,
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
    onError: (error) => setPageError(error.message),
  });
  const startGoogleDriveOAuth = useMutation({
    mutationFn: api.startGoogleDriveOAuth,
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
    onError: (error) => setPageError(error.message),
  });
  const disconnect = useMutation({
    mutationFn: ({ id }: { id: string; provider: "notion" | "google_drive" }) =>
      api.disconnectIntegration(id),
    onSuccess: (_result, variables) => {
      setNotice(
        variables.provider === "google_drive"
          ? "Google Drive disconnected."
          : "Notion workspace disconnected.",
      );
      setSyncResult(null);
      setDriveSyncResult(null);
      setSelectedPageIds([]);
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      void queryClient.invalidateQueries({ queryKey: ["notion-pages"] });
      void queryClient.invalidateQueries({ queryKey: ["documents", knowledgeBaseId] });
    },
    onError: (error) => setPageError(error.message),
  });
  const syncPages = useMutation({
    mutationFn: (pageIds: string[]) =>
      api.syncNotionPages({ knowledge_base_id: knowledgeBaseId, page_ids: pageIds }),
    onSuccess: (result) => {
      setSyncResult(result);
      setSelectedPageIds([]);
      setNotice("");
      void queryClient.invalidateQueries({ queryKey: ["notion-pages"] });
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      void queryClient.invalidateQueries({ queryKey: ["documents", knowledgeBaseId] });
    },
    onError: (error) => setPageError(error.message),
  });
  const syncDriveFiles = useMutation({
    mutationFn: (fileIds: string[]) =>
      api.syncGoogleDriveFiles({
        knowledge_base_id: knowledgeBaseId,
        file_ids: fileIds,
      }),
    onSuccess: (result) => {
      setDriveSyncResult(result);
      setNotice("");
      void queryClient.invalidateQueries({ queryKey: ["documents", knowledgeBaseId] });
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: (error) => setPageError(error.message),
  });
  const resyncDriveFiles = useMutation({
    mutationFn: () => api.resyncGoogleDriveFiles(knowledgeBaseId),
    onSuccess: (result) => {
      setDriveSyncResult(result);
      void queryClient.invalidateQueries({ queryKey: ["documents", knowledgeBaseId] });
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: (error) => setPageError(error.message),
  });

  const submitToken = (event: FormEvent) => {
    event.preventDefault();
    setPageError("");
    connectToken.mutate(integrationToken.trim());
  };
  const togglePage = (pageId: string) => {
    setSelectedPageIds((current) =>
      current.includes(pageId)
        ? current.filter((id) => id !== pageId)
        : [...current, pageId],
    );
  };
  const setTargetKnowledgeBase = (id: string) => {
    setKnowledgeBaseId(id);
    setSelectedPageIds([]);
    setSyncResult(null);
    setDriveSyncResult(null);
    setNextCursor(null);
    setCursorHistory([]);
  };
  const requestSync = (ids: string[]) => {
    setPageError("");
    syncPages.mutate(ids);
  };
  const chooseDriveFiles = async () => {
    setPageError("");
    setPickerLoading(true);
    try {
      const pickerToken = await api.googleDrivePickerToken();
      const { openGoogleDrivePicker } = await import("../lib/googlePicker");
      const selectedFiles = await openGoogleDrivePicker({
        accessToken: pickerToken.access_token,
        developerKey: pickerToken.developer_key,
        appId: pickerToken.app_id,
      });
      if (selectedFiles.length) {
        syncDriveFiles.mutate(selectedFiles.map((file) => file.id));
      }
    } catch (error) {
      setPageError(
        error instanceof Error ? error.message : "Google Picker could not be opened.",
      );
    } finally {
      setPickerLoading(false);
    }
  };

  return (
    <div className="page-content integrations-page">
      <PageHeading
        eyebrow="CONNECTED WORKSPACES"
        title="Integrations"
        description="Bring your external knowledge into DocuMind and keep it in sync."
        action={<span className="count-chip"><ShieldCheck size={13} /> Tenant-scoped connections</span>}
      />
      {pageError && <ErrorBanner message={pageError} />}
      {notice && <div className="integration-notice" role="status"><CircleCheck size={15} />{notice}<button aria-label="Dismiss" onClick={() => setNotice("")}><X size={14} /></button></div>}

      <div className="integrations-provider-grid">
        <article className="integration-provider-card notion-provider">
          <div className="integration-provider-top">
            <div className="integration-provider-icon notion-mark">N</div>
            <span className={`integration-status-pill ${notion?.status ?? "disconnected"}`}>
              <i />{notion?.status === "connected" ? "Connected" : notion?.status === "error" ? "Reconnect needed" : "Not connected"}
            </span>
          </div>
          <h2>Notion</h2>
          <p>Browse shared pages and sync their latest versions into a knowledge base.</p>
          {notion?.account_label && <div className="integration-account"><Cloud size={13} />{notion.account_label}</div>}
          <div className="integration-card-footer">
            <span>{notion?.last_synced_at ? `Last synced ${formatDate(notion.last_synced_at)}` : "No syncs yet"}</span>
            {connected ? (
              <div className="integration-actions">
              <button className="secondary-button integration-small-button" onClick={() => {
                document.getElementById("notion-browser")?.scrollIntoView({ behavior: "smooth" });
              }}>Browse pages <ArrowRight size={13} /></button>
                <button
                  className="icon-button"
                  title="Disconnect Notion"
                  aria-label="Disconnect Notion"
                  disabled={disconnect.isPending}
                  onClick={() => {
                    if (notion && window.confirm("Disconnect this Notion workspace? Stored page imports will remain.")) {
                      if (notion.connection_id) {
                        disconnect.mutate({ id: notion.connection_id, provider: "notion" });
                      }
                    }
                  }}
                ><Unplug size={15} /></button>
              </div>
            ) : (
              <button className="primary-button integration-small-button" onClick={() => {
                setConnectMethod(notion?.oauth_enabled ? "oauth" : "token");
                setShowConnectModal(true);
              }}>Connect Notion <ArrowRight size={13} /></button>
            )}
          </div>
        </article>
        <article className="integration-provider-card google-drive-provider">
          <div className="integration-provider-top">
            <div className="integration-provider-icon drive-mark">
              <svg
                viewBox="0 0 48 36"
                width="20"
                height="19"
                role="img"
                aria-label="Google Drive"
              >
                <path fill="#00832d" d="M14 2h9L12 21H3z" />
                <path fill="#ffba00" d="M25 2h9l11 19h-9z" />
                <path fill="#0066da" d="M3 23h42l-5 9H8z" />
              </svg>
            </div>
            <span className={`integration-status-pill ${googleDrive?.status ?? "disconnected"}`}>
              <i />{googleDrive?.status === "connected" ? "Connected" : googleDrive?.status === "error" ? "Reconnect needed" : "Not connected"}
            </span>
          </div>
          <h2>Google Drive</h2>
          <p>Pick files you can access and keep their latest versions in a knowledge base.</p>
          {googleDrive?.account_label && <div className="integration-account"><Cloud size={13} />{googleDrive.account_label}</div>}
          <div className="integration-card-footer">
            <span>{googleDrive?.last_synced_at ? `Last synced ${formatDate(googleDrive.last_synced_at)}` : "No syncs yet"}</span>
            {driveConnected ? (
              <div className="integration-actions">
                <button
                  className="secondary-button integration-small-button"
                  onClick={() => document.getElementById("google-drive-browser")?.scrollIntoView({ behavior: "smooth" })}
                >
                  Browse files <ArrowRight size={13} />
                </button>
                <button
                  className="icon-button"
                  title="Disconnect Google Drive"
                  aria-label="Disconnect Google Drive"
                  disabled={disconnect.isPending}
                  onClick={() => {
                    if (googleDrive?.connection_id && window.confirm("Disconnect Google Drive? Imported documents will remain.")) {
                      disconnect.mutate({ id: googleDrive.connection_id, provider: "google_drive" });
                    }
                  }}
                ><Unplug size={15} /></button>
              </div>
            ) : googleDrive?.oauth_enabled ? (
              <button
                className="primary-button integration-small-button"
                disabled={startGoogleDriveOAuth.isPending}
                onClick={() => startGoogleDriveOAuth.mutate()}
              >
                {startGoogleDriveOAuth.isPending ? <><LoaderCircle className="spin" size={13} /> Connecting…</> : <>Connect Google Drive <ArrowRight size={13} /></>}
              </button>
            ) : (
              <span className="integration-config-needed">Setup required</span>
            )}
          </div>
          {!googleDrive?.oauth_enabled && (
            <div className="integration-drive-placeholder">
              <Cloud size={15} />
              Set GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET, and GOOGLE_DRIVE_REDIRECT_URI in the backend environment to enable Google Drive.
            </div>
          )}
        </article>
      </div>

      {connected && (
        <section className="notion-browser-panel" id="notion-browser">
          <div className="notion-browser-header">
            <div>
              <span className="page-eyebrow">NOTION WORKSPACE</span>
              <h2>Browse &amp; sync pages</h2>
              <p>Choose a destination and import selected pages. Changed pages are saved as new document versions.</p>
            </div>
            <div className="notion-kb-select">
              <label htmlFor="notion-target-kb">TARGET KNOWLEDGE BASE</label>
              <div className="notion-select-wrap">
                <select
                  id="notion-target-kb"
                  value={knowledgeBaseId}
                  onChange={(event) => setTargetKnowledgeBase(event.target.value)}
                  disabled={knowledgeBases.isLoading || !knowledgeBases.data?.length}
                >
                  <option value="">Select a knowledge base</option>
                  {knowledgeBases.data?.map((base) => <option key={base.id} value={base.id}>{base.name}</option>)}
                </select>
                <ChevronDown size={14} />
              </div>
            </div>
          </div>
          {!knowledgeBases.isLoading && !knowledgeBases.data?.length && (
            <div className="notion-empty-inline">Create a knowledge base before importing Notion pages.</div>
          )}
          <div className="notion-browser-tools">
            <label className="notion-search">
              <Search size={15} />
              <input
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Search shared Notion pages…"
                aria-label="Search Notion pages"
              />
              {searchText && <button type="button" aria-label="Clear search" onClick={() => setSearchText("")}><X size={13} /></button>}
            </label>
            <span className="notion-page-count">{pages.data?.pages.length ?? 0} pages</span>
          </div>

          {pages.isLoading ? (
            <div className="notion-loading"><LoaderCircle className="spin" size={17} /> Loading shared pages…</div>
          ) : pages.isError ? (
            <div className="notion-list-empty"><FileText size={19} /><span>{pages.error.message}</span><button className="small-button" onClick={() => void pages.refetch()}>Try again</button></div>
          ) : pages.data?.pages.length ? (
            <div className="notion-page-list">
              {pages.data.pages.map((page) => (
                <NotionPageRow
                  key={page.id}
                  page={page}
                  selected={selectedPageIds.includes(page.id)}
                  syncing={syncPages.isPending}
                  onToggle={() => togglePage(page.id)}
                  onSync={() => requestSync([page.id])}
                />
              ))}
            </div>
          ) : (
            <div className="notion-list-empty"><FileText size={19} /><span>{debouncedSearch ? "No pages match this search." : "No shared pages were found for this integration."}</span></div>
          )}

          <div className="notion-browser-footer">
            <div className="notion-footer-left">
              {cursorHistory.length > 0 && <button className="text-button" onClick={() => {
                const history = [...cursorHistory];
                const previousCursor = history.pop() ?? null;
                setCursorHistory(history);
                setNextCursor(previousCursor);
              }}>Previous page</button>}
              {pages.data?.next_cursor && <button className="text-button" onClick={() => {
                setCursorHistory((current) => [...current, nextCursor]);
                setNextCursor(pages.data?.next_cursor ?? null);
              }}>Load more</button>}
            </div>
            <button
              className="primary-button notion-sync-button"
              disabled={!selectedPageIds.length || !knowledgeBaseId || syncPages.isPending}
              onClick={() => requestSync(selectedPageIds)}
            >
              {syncPages.isPending ? <><LoaderCircle className="spin" size={14} /> Syncing…</> : <><RefreshCw size={14} /> Sync selected pages{selectedPageIds.length ? ` (${selectedPageIds.length})` : ""}</>}
            </button>
          </div>

          {syncResult && (
            <div className="notion-sync-results" role="status">
              <div className="notion-sync-results-heading">
                <strong>Sync results</strong>
                <span><b>{syncResult.synced.length}</b> imported · <b>{syncResult.skipped.length}</b> unchanged · <b>{syncResult.failed.length}</b> failed</span>
              </div>
              <div className="notion-sync-result-list">
                {syncResult.synced.map((item) => <div className="notion-sync-result success" key={`synced-${item.page_id}`}><Check size={13} /><span>{item.title}</span><small>{item.version_number ? `v${item.version_number} · indexing queued` : "Indexing queued"}</small></div>)}
                {syncResult.skipped.map((item) => <div className="notion-sync-result skipped" key={`skipped-${item.page_id}`}><CircleCheck size={13} /><span>{item.title}</span><small>Unchanged</small></div>)}
                {syncResult.failed.map((item) => <div className="notion-sync-result failed" key={`failed-${item.page_id}`}><X size={13} /><span>{item.title}</span><small>{item.reason}</small></div>)}
              </div>
            </div>
          )}
        </section>
      )}

      {driveConnected && (
        <section className="notion-browser-panel google-drive-browser" id="google-drive-browser">
          <div className="notion-browser-header">
            <div>
              <span className="page-eyebrow">GOOGLE DRIVE</span>
              <h2>Pick &amp; sync files</h2>
              <p>Choose accessible files with Google Picker. Updated files are saved as new document versions.</p>
            </div>
            <div className="notion-kb-select">
              <label htmlFor="drive-target-kb">TARGET KNOWLEDGE BASE</label>
              <div className="notion-select-wrap">
                <select
                  id="drive-target-kb"
                  value={knowledgeBaseId}
                  onChange={(event) => setTargetKnowledgeBase(event.target.value)}
                  disabled={knowledgeBases.isLoading || !knowledgeBases.data?.length}
                >
                  <option value="">Select a knowledge base</option>
                  {knowledgeBases.data?.map((base) => (
                    <option key={base.id} value={base.id}>{base.name}</option>
                  ))}
                </select>
                <ChevronDown size={14} />
              </div>
            </div>
          </div>
          {!knowledgeBases.isLoading && !knowledgeBases.data?.length && (
            <div className="notion-empty-inline">Create a knowledge base before importing Drive files.</div>
          )}
          {googleDrive?.picker_enabled ? (
            <div className="google-drive-toolbar">
              <div>
                <strong>{latestDriveDocuments.length} synced Drive {latestDriveDocuments.length === 1 ? "file" : "files"}</strong>
                <span>Only files selected through this DocuMind integration are accessible.</span>
              </div>
              <div className="google-drive-actions">
                <button
                  className="secondary-button"
                  disabled={!knowledgeBaseId || resyncDriveFiles.isPending || !latestDriveDocuments.length}
                  onClick={() => resyncDriveFiles.mutate()}
                >
                  {resyncDriveFiles.isPending ? <><LoaderCircle className="spin" size={14} /> Checking…</> : <><RefreshCw size={14} /> Check for updates</>}
                </button>
                <button
                  className="primary-button"
                  disabled={!knowledgeBaseId || pickerLoading || syncDriveFiles.isPending}
                  onClick={() => void chooseDriveFiles()}
                >
                  {pickerLoading || syncDriveFiles.isPending
                    ? <><LoaderCircle className="spin" size={14} /> {pickerLoading ? "Opening Picker…" : "Importing…"}</>
                    : <><HardDrive size={14} /> Pick files from Google Drive</>}
                </button>
              </div>
            </div>
          ) : (
            <div className="integration-drive-placeholder">
              <Cloud size={15} />
              Google Picker setup is incomplete. Set GOOGLE_DRIVE_API_KEY and GOOGLE_DRIVE_APP_ID in the backend environment.
            </div>
          )}

          {driveDocuments.isLoading ? (
            <div className="notion-loading"><LoaderCircle className="spin" size={17} /> Loading synced Drive files…</div>
          ) : driveDocuments.isError ? (
            <div className="notion-list-empty"><FileText size={19} /><span>{driveDocuments.error.message}</span><button className="small-button" onClick={() => void driveDocuments.refetch()}>Try again</button></div>
          ) : latestDriveDocuments.length ? (
            <div className="google-drive-file-list">
              {latestDriveDocuments.map((document) => (
                <GoogleDriveDocumentRow
                  key={document.id}
                  document={document}
                />
              ))}
            </div>
          ) : (
            <div className="notion-list-empty"><FileText size={19} /><span>No Google Drive files have been synced to this knowledge base yet.</span></div>
          )}

          {driveSyncResult && (
            <div className="notion-sync-results" role="status">
              <div className="notion-sync-results-heading">
                <strong>Google Drive sync results</strong>
                <span><b>{driveSyncResult.synced.length}</b> imported · <b>{driveSyncResult.skipped.length}</b> unchanged · <b>{driveSyncResult.failed.length}</b> failed</span>
              </div>
              <div className="notion-sync-result-list">
                {driveSyncResult.synced.map((item) => <div className="notion-sync-result success" key={`drive-synced-${item.file_id}`}><Check size={13} /><span>{item.title}</span><small>{item.version_number ? `v${item.version_number} · indexing queued` : "Indexing queued"}</small></div>)}
                {driveSyncResult.skipped.map((item) => <div className="notion-sync-result skipped" key={`drive-skipped-${item.file_id}`}><CircleCheck size={13} /><span>{item.title}</span><small>Unchanged</small></div>)}
                {driveSyncResult.failed.map((item) => <div className="notion-sync-result failed" key={`drive-failed-${item.file_id}`}><X size={13} /><span>{item.title}</span><small>{item.reason}</small></div>)}
              </div>
            </div>
          )}
        </section>
      )}

      {showConnectModal && (
        <div className="integration-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setShowConnectModal(false);
        }}>
          <section className="integration-connect-modal" role="dialog" aria-modal="true" aria-labelledby="connect-notion-heading">
            <header>
              <div className="integration-provider-icon notion-mark">N</div>
              <div><span className="page-eyebrow">NOTION CONNECTION</span><h2 id="connect-notion-heading">Connect a workspace</h2></div>
              <button className="icon-button" aria-label="Close dialog" onClick={() => setShowConnectModal(false)}><X size={17} /></button>
            </header>
            <div className="integration-connect-tabs" role="tablist" aria-label="Connection method">
              {notion?.oauth_enabled && <button role="tab" aria-selected={connectMethod === "oauth"} className={connectMethod === "oauth" ? "active" : ""} onClick={() => setConnectMethod("oauth")}>Notion OAuth</button>}
              <button role="tab" aria-selected={connectMethod === "token"} className={connectMethod === "token" ? "active" : ""} onClick={() => setConnectMethod("token")}>Integration Token</button>
            </div>
            {connectMethod === "oauth" && notion?.oauth_enabled ? (
              <div className="integration-oauth-panel">
                <p>Authorize DocuMind to browse pages that have been shared with your Notion integration.</p>
                <button className="primary-button" disabled={startOAuth.isPending} onClick={() => startOAuth.mutate()}>
                  {startOAuth.isPending ? <><LoaderCircle className="spin" size={14} /> Opening Notion…</> : <>Connect with Notion OAuth <ExternalLink size={14} /></>}
                </button>
              </div>
            ) : (
              <form className="integration-token-form" onSubmit={submitToken}>
                <p>Create an internal integration in Notion, copy its secret, and share the pages you want DocuMind to access.</p>
                <label className="field-label">Internal Integration Token
                  <input
                    className="text-input"
                    type="password"
                    autoComplete="off"
                    value={integrationToken}
                    onChange={(event) => setIntegrationToken(event.target.value)}
                    required
                    maxLength={4096}
                    placeholder="secret_…"
                  />
                </label>
                <div className="integration-token-note"><ShieldCheck size={14} /> Token is encrypted before it is stored.</div>
                <button className="primary-button full-button" disabled={connectToken.isPending || !integrationToken.trim()}>
                  {connectToken.isPending ? <><LoaderCircle className="spin" size={14} /> Validating…</> : "Connect with Integration Token"}
                </button>
                {connectToken.isError && <p className="integration-modal-error">{connectToken.error.message}</p>}
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function NotionPageRow({
  page,
  selected,
  syncing,
  onToggle,
  onSync,
}: {
  page: NotionPage;
  selected: boolean;
  syncing: boolean;
  onToggle: () => void;
  onSync: () => void;
}) {
  const indexing = page.status === "uploaded" || page.status === "processing";
  return (
    <article className={`notion-page-row${selected ? " selected" : ""}`}>
      <label className="notion-page-select">
        <input type="checkbox" checked={selected} onChange={onToggle} disabled={indexing || syncing} />
        <span className="notion-file-icon"><FileText size={16} /></span>
        <span className="notion-page-title">
          <strong>{page.title}</strong>
          <small>{new Date(page.last_edited_time).toLocaleDateString()} · <a href={page.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>Open in Notion <ExternalLink size={10} /></a></small>
        </span>
      </label>
      <span className={`notion-page-badge${page.needs_sync ? " updated" : ""}`}>
        {indexing ? <><LoaderCircle className="spin" size={11} /> Indexing</> : page.needs_sync ? "Updated" : page.is_imported ? `Imported · v${page.version_number ?? 1}` : "Available"}
      </span>
      {page.is_imported && (
        <button className="notion-resync-button" onClick={onSync} disabled={syncing || indexing} title={page.needs_sync ? "Import the updated page as a new document version" : "Check this page for changes"}>
          <RefreshCw size={12} /> Re-sync
        </button>
      )}
    </article>
  );
}

function GoogleDriveDocumentRow({
  document,
}: {
  document: Document;
}) {
  const indexing = document.status === "uploaded" || document.status === "processing";
  return (
    <article className="notion-page-row google-drive-file-row">
      <span className="notion-file-icon drive-file-icon"><HardDrive size={15} /></span>
      <span className="notion-page-title">
        <strong>{document.filename}</strong>
        <small>
          v{document.version_number} · {document.external_last_modified
            ? `Modified ${new Date(document.external_last_modified).toLocaleDateString()}`
            : "Drive file"}
          {document.external_url && (
            <> · <a href={document.external_url} target="_blank" rel="noreferrer">Open in Drive <ExternalLink size={10} /></a></>
          )}
        </small>
      </span>
      <span className={`notion-page-badge${indexing ? " updated" : ""}`}>
        {indexing ? <><LoaderCircle className="spin" size={11} /> Indexing</> : document.status}
      </span>
    </article>
  );
}
