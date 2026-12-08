# V7: expanded source shelf covered the app sidebar at 1024-1279px

- Symptom: on 1024-1279px the expanded "Thư mục nguồn" shelf (a `position: fixed` overlay)
  opened at `left: 0`, on top of the 234px V7 sidebar, away from the rail it expanded from.
- Root cause: the overlay predates the V7 frame, when the workspace shell started at the
  viewport's left edge. Inside `AppFrame` the shell starts after the sidebar.
- Fix: `MainLayout` measures the workspace header and sets `--ws-left` (beside `--ws-top`) on
  `.workspace-shell` from 1024px; the overlay uses `left-[var(--ws-left,0px)]`.
- Regression: `FE/e2e-fixture/upload-cta-lifecycle.spec.js` "tablet: chooser works across rail,
  shelf..." asserts the shelf starts at the shell's left edge and reaches the viewport bottom
  (fails with 234px offset on the old code).
- Found by Codex review (round 3).
