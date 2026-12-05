// Render a downloaded export artifact (SVG markup, or an <img> of a raster) so a test can measure it.
// FLAKY-2: in a fresh window. `page.setContent` alone replaces the document but keeps the window, so
// the app's scripts and Vite's dev-server client keep running; on Firefox the client reloads the
// fixture page after the artifact is set, and the measurement then reads the app instead.
// about:blank is a navigation, so the old window and every script in it are discarded first.
export async function renderArtifact(page, html) {
  await page.goto("about:blank");
  await page.setContent(html);
}
