// V93-F5 (P14): when the browser blocks local storage, theme, panel layout, hints and Notes cannot
// be kept. One notice (dismissible for this page load) says so instead of settings silently vanishing.
// Mounted once, in App, outside <Suspense>: an earlier render-time module flag lost the notice when a
// lazy route suspended the first render (agy review of #233).
import { useState } from "react";
import { storageBlocked } from "../../utils/storageBlocked";

export default function StorageNotice() {
  const [blocked] = useState(storageBlocked);
  const [open, setOpen] = useState(true);
  if (!blocked || !open) return null;
  return (
    <div data-storage-notice="" role="status" className="storage-notice">
      <span>Trình duyệt đang chặn lưu cục bộ: giao diện, bố cục và ghi chú bạn đổi chỉ giữ trong phiên này.</span>
      <button type="button" onClick={() => setOpen(false)}>Đã hiểu</button>
    </div>
  );
}
