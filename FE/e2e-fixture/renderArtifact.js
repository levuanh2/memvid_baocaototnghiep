// Render a downloaded export artifact (SVG markup, or an <img> of a raster) so a test can measure it.
export async function renderArtifact(page, html) {
  await page.setContent(html);
}
