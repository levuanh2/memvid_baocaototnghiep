import { useContext } from "react";
import { AuthContext } from "./context";

// Own module (not useAuth.js): many tests vi.mock("useAuth") with only `useAuth`, and the app
// chrome (sidebar, top bar) must still render there, signed out.
/** For app chrome that also renders without an AuthProvider. */
export function useOptionalAuth() {
  return useContext(AuthContext) ?? { user: null, logout: async () => {} };
}
