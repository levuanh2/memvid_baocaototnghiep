// Full page load: the browser drops every in-memory store at once (query cache, page state,
// study selection...). Used when a different person signs in on a page that already held
// someone's data. Own module so tests can replace it (jsdom has no navigation).
export function taiLaiTrang() {
  window.location.reload();
}
