import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { dungHoSo, chuCaiDaiDien, anhDaiDien, nhanNhaCungCap, nhanVaiTro } from "./hoSoNguoiDung";
import ProfileView from "../components/Layout/ProfileView";
import Modal from "../components/ui/Modal";

const SRC = dirname(fileURLToPath(import.meta.url));
const doc = (p) => readFileSync(join(SRC, "..", p), "utf8");
const NGUON_MOI = [
  "auth/hoSoNguoiDung.js",
  "components/Layout/ProfileDrawer.jsx",
  "components/Layout/ProfileView.jsx",
  "components/Layout/AccountMenu.jsx",
  "components/ui/Avatar.jsx",
];

/** Gom mọi chuỗi thấy được trong cây element: text con + giá trị prop dạng chuỗi. */
function chuoiTrongCay(node, out = []) {
  if (node == null || node === false || node === true) return out;
  if (typeof node === "string" || typeof node === "number") { out.push(String(node)); return out; }
  if (Array.isArray(node)) { for (const n of node) chuoiTrongCay(n, out); return out; }
  if (typeof node === "object" && node.props) {
    for (const [k, v] of Object.entries(node.props)) {
      if (k === "children" || k === "className" || k === "style") continue;
      if (typeof v === "string") out.push(v);
    }
    chuoiTrongCay(node.props.children, out);
  }
  return out;
}

const NGUOI_DAY_DU = {
  id: "u-1",
  display_name: "Nguyễn Hữu Lực",
  email: "luc@example.com",
  role: "admin",
  provider: "local",
  avatar: "https://cdn.example.com/upload/avatar/91.jpg",
};
const NGUOI_LOCAL = { id: "u-2", display_name: "Trần Bình", email: "binh@vidu.com", role: "learner" };

const ve = (user, open = true) =>
  (open ? ProfileView({ hoSo: dungHoSo(user), onClose: () => {} }) : null);

describe("1. ngăn hồ sơ mở", () => {
  it("open=true ⇒ có cây element; open=false ⇒ null", () => {
    expect(ve(NGUOI_DAY_DU, true)).not.toBeNull();
    expect(ve(NGUOI_DAY_DU, false)).toBeNull();
  });

  it("chưa đăng nhập ⇒ null, không dựng hồ sơ rỗng", () => {
    expect(dungHoSo(null)).toBeNull();
    expect(ProfileView({ hoSo: null, onClose: () => {} })).toBeNull();
  });

  it("đi qua Modal — tức là thừa hưởng Escape/bấm-ra-ngoài/nút đóng có sẵn", () => {
    expect(ve(NGUOI_DAY_DU).type).toBe(Modal);
  });
});

describe("2. tên · email · vai trò", () => {
  it("hiện đủ khi user trả đủ", () => {
    const t = chuoiTrongCay(ve(NGUOI_DAY_DU));
    expect(t).toContain("Nguyễn Hữu Lực");
    expect(t).toContain("luc@example.com");
    expect(t).toContain("Quản trị");
    expect(t).toContain("StudyMap");
  });

  it("vai trò dịch sang tiếng Việt, vai trò lạ giữ nguyên văn", () => {
    expect(nhanVaiTro("learner")).toBe("Học viên");
    expect(nhanVaiTro("teacher")).toBe("Giảng viên");
    expect(nhanVaiTro("admin")).toBe("Quản trị");
    expect(nhanVaiTro("Faculty")).toBe("Faculty");
    expect(nhanVaiTro("")).toBeNull();
  });

  it("thiếu trường ⇒ MẤT dòng, không hiện ô trống có nhãn", () => {
    const hs = dungHoSo({ email: "x@vidu.com" });
    expect(hs.dong.map((d) => d.khoa)).toEqual(["email"]);
  });

  it("không có tên thì lấy phần trước @, không lấy id", () => {
    expect(dungHoSo({ id: "u-9", email: "binh@vidu.com" }).ten).toBe("binh");
  });
});

describe("3. nhà cung cấp", () => {
  it("chỉ ánh xạ local; provider lạ hoặc NKS cũ không hiện nhãn NKS", () => {
    expect(nhanNhaCungCap(undefined)).toBeNull();
    expect(nhanNhaCungCap("")).toBeNull();
    expect(nhanNhaCungCap("nks")).toBeNull();
    expect(nhanNhaCungCap("LOCAL")).toBe("StudyMap");
    expect(dungHoSo(NGUOI_LOCAL).dong.map((d) => d.khoa)).not.toContain("provider");
  });
});

describe("4. ảnh đại diện khi có URL", () => {
  it("URL https đi thẳng vào cây", () => {
    expect(chuoiTrongCay(ve(NGUOI_DAY_DU))).toContain(NGUOI_DAY_DU.avatar);
  });

  it("chỉ nhận https tuyệt đối — mọi thứ khác rơi về chữ cái", () => {
    expect(anhDaiDien({ avatar: "https://cdn.example.com/x.jpg" })).toBe("https://cdn.example.com/x.jpg");
    expect(anhDaiDien({ avatar: "http://cdn.example.com/x.jpg" })).toBeNull();
    expect(anhDaiDien({ avatar: "data:image/png;base64,iVBOR" })).toBeNull();
    expect(anhDaiDien({ avatar: "javascript:alert(1)" })).toBeNull();
    expect(anhDaiDien({ avatar: "/upload/91.jpg" })).toBeNull();
    expect(anhDaiDien({})).toBeNull();
  });
});

describe("5. không có ảnh ⇒ chữ cái", () => {
  it("dựng chữ cái từ tên", () => {
    expect(chuCaiDaiDien("Nguyễn Hữu Lực", "a@b.c")).toBe("NL");
    expect(chuCaiDaiDien("Bình", "a@b.c")).toBe("BÌ");
    expect(chuCaiDaiDien("", "binh@vidu.com")).toBe("B");
    expect(chuCaiDaiDien("", "")).toBe("?");
  });

  it("hồ sơ không ảnh vẫn có chữ cái trong cây", () => {
    const hs = dungHoSo(NGUOI_LOCAL);
    expect(hs.avatar).toBeNull();
    expect(chuoiTrongCay(ve(NGUOI_LOCAL))).toContain("TB");
  });

  it("chữ cái LUÔN được dựng, kể cả khi có ảnh", () => {
    expect(dungHoSo(NGUOI_DAY_DU).chuCai).toBe("NL");
  });
});

describe("6. tài khoản local", () => {
  it("hiện tên/email/vai trò, không có nội dung NKS", () => {
    const t = chuoiTrongCay(ve(NGUOI_LOCAL));
    expect(t).toContain("Trần Bình");
    expect(t).toContain("binh@vidu.com");
    expect(t).toContain("Học viên");
    expect(t.join(" ")).not.toContain("NKS");
  });

  it("payload tối thiểu từ `/auth/me` không làm vỡ gì", () => {
    const u = { id: "u-3", email: "a@vidu.com", display_name: "A", role: "learner" };
    expect(dungHoSo(u).dong.map((d) => d.khoa)).toEqual(["email", "role"]);
    expect(ve(u)).not.toBeNull();
  });
});

describe("7. ngăn hồ sơ đóng", () => {
  it("onClose truyền thẳng xuống Modal", () => {
    const dong = () => {};
    const el = ProfileView({ hoSo: dungHoSo(NGUOI_DAY_DU), onClose: dong });
    expect(el.props.onClose).toBe(dong);
    expect(el.props.title).toBe("Hồ sơ tài khoản");
  });
});

describe("8. không có bí mật nào được giữ lại", () => {
  it("không file nào chạm localStorage/sessionStorage", () => {
    for (const f of NGUON_MOI) {
      expect(doc(f), f).not.toMatch(/localStorage|sessionStorage|indexedDB/);
    }
  });

  it("hồ sơ dựng ra không mang theo token dù user có lỡ chứa", () => {
    const hs = dungHoSo({ ...NGUOI_DAY_DU, access_token: "eyJ0eXAiOiJKV1Q", password: "12345678" });
    const phang = JSON.stringify(hs);
    expect(phang).not.toContain("eyJ0eXAiOiJKV1Q");
    expect(phang).not.toContain("12345678");
    expect(Object.keys(hs)).not.toContain("access_token");
  });
});

describe("9. mở hồ sơ không sinh request nào", () => {
  it("phần HIỂN THỊ không import utils/api", () => {
    for (const f of ["auth/hoSoNguoiDung.js", "components/Layout/ProfileDrawer.jsx",
                     "components/Layout/ProfileView.jsx", "components/ui/Avatar.jsx",
                     "components/Layout/AccountMenu.jsx"]) {
      expect(doc(f), f).not.toMatch(/utils\/api|apiFetch|\bfetch\s*\(/);
    }
  });

  it("dựng hồ sơ là phép thuần: gọi hai lần cho kết quả bằng nhau", () => {
    expect(dungHoSo(NGUOI_DAY_DU)).toEqual(dungHoSo(NGUOI_DAY_DU));
  });
});
