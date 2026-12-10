import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { loginUser } from "./api";
import { PROVIDER_MAC_DINH, PROVIDERS, kiemTra } from "../auth/loginForm";

const realFetch = globalThis.fetch;
const realLS = globalThis.localStorage;

beforeEach(() => {
  globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
  globalThis.fetch = vi.fn(async () => ({
    ok: true,
    status: 200,
    json: async () => ({ token: "studymap-token", user: { id: "u1", role: "learner", provider: "local" } }),
  }));
});
afterEach(() => { globalThis.fetch = realFetch; globalThis.localStorage = realLS; });

const thanGui = () => JSON.parse(globalThis.fetch.mock.calls[0][1].body);

describe("thân yêu cầu /auth/login", () => {
  it("chỉ gửi {email, password}, không có khoá provider hay username", async () => {
    await loginUser({ email: "a@b.c", password: "matkhau123" });
    const body = thanGui();
    expect(body).toEqual({ email: "a@b.c", password: "matkhau123" });
    expect("provider" in body).toBe(false);
    expect("username" in body).toBe(false);
  });

  it("gọi POST /auth/login với Content-Type JSON", async () => {
    await loginUser({ email: "a@b.c", password: "matkhau123" });
    const [url, opts] = globalThis.fetch.mock.calls[0];
    expect(String(url)).toContain("/auth/login");
    expect(opts.method).toBe("POST");
    expect(opts.headers["Content-Type"]).toBe("application/json");
  });

  it("chỉ nhận token StudyMap + user công khai", async () => {
    const ra = await loginUser({ email: "a@b.c", password: "matkhau123" });
    expect(Object.keys(ra).sort()).toEqual(["token", "user"]);
    expect(JSON.stringify(ra)).not.toMatch(/access_token/i);
  });

  it("lỗi backend nổi lên nguyên vẹn để AuthContext dịch sang câu tiếng Việt", async () => {
    globalThis.fetch = vi.fn(async () => ({
      ok: false, status: 401, json: async () => ({ error: "invalid_credentials" }),
    }));
    await expect(loginUser({ email: "a@b.c", password: "sai" }))
      .rejects.toMatchObject({ status: 401, code: "invalid_credentials" });
  });
});

describe("loginForm — chỉ đăng nhập local", () => {
  it("mặc định và duy nhất là local", () => {
    expect(PROVIDER_MAC_DINH).toBe("local");
    expect(PROVIDERS).toEqual(["local"]);
  });

  it("bắt đúng email và mật khẩu ≥ 8 ký tự", () => {
    expect(kiemTra({ email: "khong-phai-email", password: "matkhau123" })).toMatch(/Email/);
    expect(kiemTra({ email: "a@b.c", password: "ngan" })).toMatch(/8 ký tự/);
    expect(kiemTra({ email: "a@b.c", password: "matkhau123" })).toBeNull();
  });
});
