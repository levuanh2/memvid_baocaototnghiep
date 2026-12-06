// Workspace architecture (approved audit) — the central region that used to be
// bare `<ChatArea/>` now switches between Chat / MindMap / Summary. All three
// panes that have EVER had data stay mounted (toggled via CSS `hidden`, not
// conditional JSX) so:
//   - switching tabs never remounts ChatArea (streaming/history intact),
//   - switching tabs never re-inits mind-elixir or re-fetches the summary,
//   - the mindmap canvas is never recreated by a mode switch (only by a real
//     document/mindmap change — MindElixirView's own effect keys on `data?.id`).
// MindMap/Summary only mount the real MindElixirView/SummaryPane the FIRST
// time they have data — before that, the mode switch is still fully
// reachable (IA pass, round 5: no more disabled tabs) and shows
// WorkspaceEmptyState with one contextual "Create" CTA instead.
import ChatArea from "./ChatArea";
import MindElixirView from "../mindmap/MindElixirView";
import SummaryPane from "./SummaryPane";
import SummaryPicker from "./SummaryPicker";
import WorkspaceEmptyState from "./WorkspaceEmptyState";
import ReaderPane from "./ReaderPane";
import NotesPane from "../study/NotesPane";

const paneClass = (active) => (active ? "flex-1 min-h-0" : "hidden");

// Round 11 (mockup parity, explicit user decision) — LessonHeader.jsx
// (title + mode-switch tabs row) is REMOVED. Its mode-switch moved up into
// MainLayout's own single merged header (see MainLayout.jsx's `MODE_TABS`);
// its title/selection-count display had no equivalent slot in the merged
// header and is dropped, matching the approved reference image (the left
// source drawer and each pane's own in-content state already show
// selection/title info — Mind Map's own toolbar row keeps its title,
// ChatArea's own goal banner keeps selection state). `mode` is still a
// required prop here — this component still uses it for the actual pane-
// switching logic below, untouched.
export default function WorkspaceContainer({
  mode,
  chatProps, mindmapData, mindmapInitialLoading, mindmapLoadError, summaryData, controller,
  onMindmapAction, onSummaryAction, onSummaryContextChange,
  // { items, select, create, creating } from SidebarRight via MainLayout.
  summaryLibrary = null,
  // True until the right panel has reported the summary list for the first time; used only
  // while `summaryLibrary` is still null (nothing reported yet).
  summaryListLoading = false,
  // P2 fix: generation-in-progress/failed status for the no-map-yet case —
  // WorkspaceEmptyState has no other way to know a job is running.
  mindmapCreating, mindmapJobLabel, mindmapJobProgress, mindmapJobError, onRetryMindmap,
  readerCitation = null,
  // V93-F2: ReaderPane's "Ghi chú đoạn này" -> staged Notes draft (MainLayout).
  onReaderNote = null,
  // W1-4: whether the library has ANY document at all (not just whether one
  // is selected) and the upload trigger, both computed/owned by MainLayout
  // — see its own comment on `uploadTriggerRef` and `hasAnyDocuments`.
  hasAnyDocuments = true, onUploadDocument,
  // V9.3 P5b: { active, userId, selectedSources } for the browser-only notes pane.
  notesProps = null,
}) {
  const hasMindmap = Boolean(mindmapData?.data);
  const hasSummary = Boolean(summaryData);
  const selectedSources = chatProps?.selectedSources || [];

  return (
    <div className="flex flex-1 flex-col min-w-0 min-h-0">
      <div className={paneClass(mode === "chat")}>
        <ChatArea {...chatProps} />
      </div>

      {/* Keep the reader mounted so its scroll position, selected document and loaded pages
          survive mode switches and Focus Mode. */}
      <div className={paneClass(mode === "reader")}>
        <ReaderPane active={mode === "reader"} selectedSources={selectedSources} citation={readerCitation} onNote={onReaderNote} />
      </div>

      <div className={paneClass(mode === "mindmap")}>
        {hasMindmap ? (
          <MindElixirView
            data={mindmapData.data}
            onRegenerate={mindmapData.onRegenerate}
            regenerating={mindmapData.regenerating}
            controller={controller}
          />
        ) : (
          <WorkspaceEmptyState
            kind="mindmap"
            selectedCount={selectedSources.length}
            hasAnyDocuments={hasAnyDocuments}
            onUpload={onUploadDocument}
            onCreate={onMindmapAction}
            loading={mindmapInitialLoading}
            error={mindmapLoadError}
            creating={mindmapCreating}
            jobLabel={mindmapJobLabel}
            jobProgress={mindmapJobProgress}
            jobError={mindmapJobError}
            onRetry={onRetryMindmap}
          />
        )}
      </div>

      <div className={paneClass(mode === "summary")}>
        {hasSummary ? (
          <SummaryPane data={summaryData} onContextChange={onSummaryContextChange} noteUserId={notesProps?.userId ?? null}
            toolbarExtra={summaryLibrary && (
              <SummaryPicker items={summaryLibrary.items} selectedId={summaryData?.id ?? null}
                onSelect={summaryLibrary.select} onCreate={summaryLibrary.create}
                creating={summaryLibrary.creating} canCreate={selectedSources.length > 0} compact />
            )} />
        ) : (
          <WorkspaceEmptyState kind="summary" selectedCount={selectedSources.length}
            hasAnyDocuments={hasAnyDocuments} onUpload={onUploadDocument} onCreate={onSummaryAction}
            loading={summaryLibrary ? summaryLibrary.loading : summaryListLoading}
            error={summaryLibrary?.items?.length ? null : summaryLibrary?.loadError}
            onRetryLoad={summaryLibrary?.retryLoad}
            creating={summaryLibrary?.creating} jobLabel={summaryLibrary?.jobLabel}>
            {summaryLibrary?.items?.length > 0 && (
              <div className="mt-2 flex flex-col items-center gap-1.5">
                <p className="text-caption text-text-muted">Hoặc mở tóm tắt đã có</p>
                <SummaryPicker items={summaryLibrary.items} onSelect={summaryLibrary.select} />
              </div>
            )}
          </WorkspaceEmptyState>
        )}
      </div>

      {notesProps && (
        <div className={paneClass(mode === "notes")}>
          <NotesPane {...notesProps} />
        </div>
      )}
    </div>
  );
}
