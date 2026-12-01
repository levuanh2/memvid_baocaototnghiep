// V93-F5 (P14): when the browser blocks local storage, theme, panel layout, hints and Notes cannot
// be kept. One notice (per page load, dismissible) says so instead of settings silently vanishing.
import { useState } from "react";
import { storageBlocked } from "../../utils/storageBlocked";

// ponytail: one notice per page load across instances via a module flag; no context needed.
let claimed = false;

export default function StorageNotice() {
  const [mine] = useState(() => {
    if (claimed || !storageBlocked()) return false;
    claimed = true;
    return true;
  });
  const [open, setOpen] = useState(true);
  if (!mine || !open) return null;
  return (
    <div data-storage-notice="" role="status" className="storage-notice">
      <span>Trình duyệt đang chặn lưu cục bộ: giao diện, bố cục và ghi chú bạn đổi chỉ giữ trong phiên này.</span>
      <button type="button" onClick={() => setOpen(false)}>Đã hiểu</button>
    </div>
  );
}
