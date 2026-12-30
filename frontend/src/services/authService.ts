import { request, setAuthToken, removeAuthToken } from "./api";
import { User, AuthToken } from "@/types";

export interface RegisterPayload {
  email: string;
  password: string;
  full_name: string;
  role?: "admin" | "engineer" | "viewer";
}

export interface LoginPayload {
  email: string;
  password: string;
}

export const authService = {
  async register(payload: RegisterPayload): Promise<User> {
    return request<User>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async login(payload: LoginPayload): Promise<AuthToken> {
    const token = await request<AuthToken>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setAuthToken(token.access_token);
    return token;
  },

  async demoLogin(): Promise<AuthToken> {
    const token = await request<AuthToken>("/api/v1/auth/demo-login", {
      method: "POST",
    });
    setAuthToken(token.access_token);
    return token;
  },

  async getMe(): Promise<User> {
    return request<User>("/api/v1/auth/me", {
      method: "GET",
    });
  },

  async getOidcConfig(): Promise<{ enabled: boolean; issuer?: string | null; client_id?: string | null }> {
    try {
      return await request<{ enabled: boolean; issuer?: string | null; client_id?: string | null }>("/api/v1/auth/oidc/config", {
        method: "GET",
      });
    } catch {
      return { enabled: false };
    }
  },

  async startOidcLogin(): Promise<{ enabled: boolean; authorize_url: string; state: string }> {
    return request<{ enabled: boolean; authorize_url: string; state: string }>("/api/v1/auth/oidc/login", {
      method: "GET",
    });
  },

  logout(): void {
    removeAuthToken();
  },
};

