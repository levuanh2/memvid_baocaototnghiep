## V7 app frame: what the redesign changed under existing tests (2026-12-07)

**Context:** the owner asked for the signed-in app to match the reference design
(sidebar, top bar, page heading). Every StudyShell page, the workspace (`MainLayout`, from
1024px) and the account page now render inside `components/study/AppFrame.jsx`.

**Things that broke and why (fixed in the same branch):**

- `MainLayout` unit tests mock `react-router-dom` with only `Link` and `useNavigate`. The frame
  calls `useLocation`, so 15 files failed with `No "useLocation" export is defined`. The mocks
  now return `useLocation: () => ({ pathname: "/app" })`. Any new component under the frame
  must either avoid new router hooks or update those mocks.
- `container.firstElementChild` is no longer the workspace shell; tests use
  `.workspace-shell`.
- The workspace header lost its own theme toggle and (from 1024px) its account menu: both live
  in `AppTopbar`. They are rendered by width (`viewportWidth >= 1024`), not hidden with CSS, so
  exactly one account menu exists in the DOM.
- Mode tabs show from 1280px (were 1600px) and panel labels from 1440px: the frame took the
  brand, library link, theme and account out of that row.
- The reference copy says "Thêm tài liệu" and "Sơ đồ kiến thức". The V4.1 label tests
  (`toolsUploadLabels`, `mapNames`) forbid both; owner rules win: "Tải tài liệu lên",
  "Sơ đồ tư duy".

**Review findings fixed (Codex, two rounds):** drawer focus/inert/restore; review guide paths
marked the wrong sidebar item; review Idempotency-Key regenerated per click; notification
filter race; library grid arrow keys (up/down now move a row: `phimDanhSach(..., { cot })`);
Focus Mode left the sidebar visible; phones had no way into the drawer from the workspace;
profile page had no skip link and allowed navigation mid-save (`AppFrame navLocked`).

**Prevention:** a page that joins the frame needs a skip link to `#main-content`, a
`crumb`, and a check that its unit tests' router mock covers `useLocation` and `Link`.
