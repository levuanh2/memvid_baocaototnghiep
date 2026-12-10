// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ProfilePage from "./ProfilePage";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const navigate = vi.fn();
let locationKey = "abc123";
vi.mock("react-router-dom", () => ({
  useNavigate: () => navigate,
  useLocation: () => ({ key: locationKey, pathname: "/app/profile" }),
  // V7: the page sits in the app frame (sidebar and top bar links).
  Link: ({ children, to, ...rest }) => <a href={to} {...rest}>{children}</a>,
}));

let mockUser = null;
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: mockUser }) }));

vi.mock("../components/ui/Toaster", () => ({ toast: () => {} }));

const LEGACY_NKS_USER = { email: "cu@vidu.com", display_name: "Nguyễn Khôi", provider: "nks" };
const LOCAL_USER = { email: "local@vidu.com", display_name: "Người Dùng", provider: "local" };

let container, root;
beforeEach(() => {
  locationKey = "abc123";
});
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove(); container = null; root = null;
  vi.clearAllMocks();
});

async function renderReady(user) {
  mockUser = user;
  container = document.createElement("div"); document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<ProfilePage />));
  return container;
}

describe("Round 7 full-page Profile", () => {
  it("renders as a real page (no dialog role) and focuses the heading", async () => {
    const c = await renderReady(LOCAL_USER);
    expect(c.querySelector('[role="dialog"]')).toBeNull();
    const h1 = c.querySelector("h1");
    expect(h1?.textContent).toBe("Hồ sơ tài khoản");
    expect(document.activeElement).toBe(h1);
  });

  it("back button navigates(-1) when opened via app navigation, and to /app when opened directly", async () => {
    let c = await renderReady(LOCAL_USER);
    const back = () => c.querySelector('button[aria-label="Quay lại"]');
    await act(async () => back().click());
    expect(navigate).toHaveBeenCalledWith(-1);

    navigate.mockClear();
    locationKey = "default";
    if (root) act(() => root.unmount());
    c = await renderReady(LOCAL_USER);
    await act(async () => back().click());
    expect(navigate).toHaveBeenCalledWith("/app");
  });

  it("never exposes an external edit button for local or legacy provider values", async () => {
    let c = await renderReady(LOCAL_USER);
    expect([...c.querySelectorAll("button")].some((b) => b.textContent.includes("Chỉnh sửa"))).toBe(false);

    if (root) act(() => root.unmount());
    c = await renderReady(LEGACY_NKS_USER);
    expect([...c.querySelectorAll("button")].some((b) => b.textContent.includes("Chỉnh sửa"))).toBe(false);
    expect(c.textContent).not.toContain("NKS");
  });
});
