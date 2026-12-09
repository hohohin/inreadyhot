import type {
  AiStatus,
  AnnotationSummary,
  AnnotationUpdatePayload,
  BatchListResponse,
  BoardType,
  ContentDetail,
  ContentListResponse,
  ContentType,
  CreatorCreatePayload,
  CreatorListResponse,
  CreatorUpdatePayload,
  DigestLatestResponse,
  LoginResponse,
  NicheListResponse,
  NicheOut,
  NicheUpdatePayload,
  Platform,
  SeedCreatorOut,
  TeamStatus,
  TriggerBatchResponse,
  UserInfo,
} from "./types";

const base = (process.env.NEXT_PUBLIC_API_BASE_URL || "").replace(/\/+$/, "").replace(/\/api\/v1$/, "");
const prefix = base + "/api/v1";
export const tokenKey = "halfday.access_token";
const userKey = "halfday.user";

export function resolveMediaUrl(url: string | null | undefined) {
  if (!url) return null;
  if (/^https?:\/\//i.test(url)) return url;
  if (/^[a-z][a-z\d+.-]*:|^[/\\]{2}/i.test(url)) return null;
  return base + "/" + url.replace(/^\/+/, "");
}

export function clearSession() {
  localStorage.removeItem(tokenKey);
  localStorage.removeItem(userKey);
}

export function loginPath() {
  const next = window.location.pathname + window.location.search;
  return next === "/" ? "/login" : "/login?next=" + encodeURIComponent(next);
}

function detailMessage(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((item) => {
        if (typeof item?.msg !== "string") return detailMessage(item);
        const field = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
        return [field, item.msg].filter(Boolean).join(" · ");
      })
      .filter(Boolean)
      .join("；");
  if (detail && typeof detail === "object" && "message" in detail) return detailMessage(detail.message);
  return "";
}

async function request<T>(path: string, method = "GET", payload?: unknown): Promise<T> {
  const isLogin = path === "/auth/login";
  const token = !isLogin && typeof window !== "undefined" ? localStorage.getItem(tokenKey) : null;
  const headers = new Headers({ Accept: "application/json" });
  if (token) headers.set("Authorization", "Bearer " + token);
  if (payload !== undefined) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(prefix + path, {
      method,
      headers,
      cache: "no-store",
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
  } catch {
    throw new Error("无法连接到 API 服务，请检查网络后重试。");
  }
  if (
    response.status === 401 &&
    !isLogin &&
    typeof window !== "undefined" &&
    token === localStorage.getItem(tokenKey)
  ) {
    clearSession();
    if (window.location.pathname !== "/login") window.location.replace(loginPath());
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(detailMessage(body?.detail) || "请求失败（HTTP " + response.status + "）");
  }
  return response.json() as Promise<T>;
}

export async function login(username: string, password: string) {
  const result = await request<LoginResponse>("/auth/login", "POST", { username, password });
  localStorage.setItem(userKey, JSON.stringify(result.user));
  localStorage.setItem(tokenKey, result.access_token);
  return result;
}

export async function getMe() {
  const user = await request<UserInfo>("/auth/me");
  localStorage.setItem(userKey, JSON.stringify(user));
  return user;
}

export const getBatches = (limit = 28) => request<BatchListResponse>("/batches?limit=" + limit);
export const triggerBatch = () => request<TriggerBatchResponse>("/batches/trigger", "POST");

export interface ContentParams {
  batch_id?: number;
  niche?: string;
  platforms?: Platform[] | string;
  content_type?: ContentType;
  board_type?: BoardType;
  team_status?: TeamStatus | string;
  assignee?: string;
  q?: string;
  ai_status?: AiStatus;
  page?: number;
  page_size?: number;
}

function query(params: object) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value == null) continue;
    const text = Array.isArray(value) ? value.join(",") : String(value);
    if (text) search.set(key, text);
  }
  return search.size ? "?" + search.toString() : "";
}

export const getContents = (params: ContentParams = {}) =>
  request<ContentListResponse>("/contents" + query(params));
export const getContentDetail = (id: number) => request<ContentDetail>(`/contents/${id}`);
export const updateAnnotation = (id: number, payload: AnnotationUpdatePayload) =>
  request<AnnotationSummary>(`/contents/${id}/annotation`, "PATCH", payload);
export const getCreators = (params: { platform?: string; niche?: string; status?: string } = {}) =>
  request<CreatorListResponse>("/creators" + query(params));
export const createCreator = (payload: CreatorCreatePayload) =>
  request<SeedCreatorOut>("/creators", "POST", payload);
export const approveCreator = (id: number) => request<SeedCreatorOut>(`/creators/${id}/approve`, "POST");
export const updateCreator = (id: number, payload: CreatorUpdatePayload) =>
  request<SeedCreatorOut>(`/creators/${id}`, "PATCH", payload);
export const getNiches = () => request<NicheListResponse>("/niches");
export const getNiche = (slug: string) => request<NicheOut>("/niches/" + encodeURIComponent(slug));
export const updateNiche = (slug: string, payload: NicheUpdatePayload) =>
  request<NicheOut>("/niches/" + encodeURIComponent(slug), "PATCH", payload);
export const getLatestDigest = () => request<DigestLatestResponse>("/digest/latest");
