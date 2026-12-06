// V93-F5 (P14): true when this browser refuses local storage (private mode, policy, quota).
const PROBE = "studymap.storage-probe";

export function storageBlocked() {
  try {
    window.localStorage.setItem(PROBE, "1");
    window.localStorage.removeItem(PROBE);
    return false;
  } catch {
    return true;
  }
}
