// V93-F5 (P2): 403 (not this user's) or 404 (gone) for the item a page opens: one safe
// not-found / no-access state. Kept out of studyApi.js so page tests that mock the API module keep
// the real check.
export const laKhongTimThay = (e) => e?.status === 403 || e?.status === 404;
