export type Platform = "douyin" | "xiaohongshu" | "wechat_channels" | "tiktok";
export type ContentType = "video" | "image_post";
export type BoardType = "trending" | "outlier";
export type TeamStatus = "new" | "reviewing" | "selected" | "produced" | "ignored";
export type AiStatus = "pending" | "relevant" | "irrelevant" | "failed";

export interface UserInfo {
  username: string;
  display_name: string;
  role: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
}

export type PlatformStatItem = Record<string, unknown>;
export type AiStatsSummary = Record<string, unknown>;

export interface BatchSummary {
  id: number;
  batch_key: string;
  scheduled_at: string;
  started_at: string | null;
  finished_at: string | null;
  status: string;
  platform_stats: Record<string, PlatformStatItem>;
  ai_stats: AiStatsSummary;
  digest_sent_at: string | null;
}

export interface BatchListResponse {
  items: BatchSummary[];
  latest_batch_id: number | null;
}

export interface TriggerBatchResponse {
  batch_id: number;
  batch_key: string;
  status: string;
}

export interface AnnotationSummary {
  status: TeamStatus;
  assignee: string | null;
  note: string | null;
  updated_by: string | null;
  updated_at: string | null;
}

export interface AnnotationUpdatePayload {
  status: TeamStatus;
  assignee?: string | null;
  note?: string | null;
}

export interface ContentCard {
  id: number;
  platform: Platform | string;
  content_id: string;
  content_type: ContentType | string;
  creator_uid: string;
  creator_nickname: string | null;
  source_type: string;
  title: string | null;
  published_at: string | null;
  origin_url: string | null;
  cover_oss_url: string | null;
  media_count: number;
  niche_slugs: string[];
  ai_status: AiStatus | string;
  ai_product_type: string | null;
  ai_selling_points: string[];
  ai_summary: string | null;
  ai_tags: string[];
  latest_we: number;
  latest_delta_we_12h: number;
  latest_velocity: number;
  latest_norm_score: number;
  latest_outlier: number;
  latest_plays: number | null;
  annotation: AnnotationSummary;
}

export interface ContentListResponse {
  items: ContentCard[];
  total: number;
  page: number;
  page_size: number;
  batch_id: number | null;
  empty_hint: string | null;
}

export interface SnapshotPoint {
  batch_id: number;
  batch_key: string;
  captured_at: string;
  likes: number;
  comments: number;
  collects: number;
  shares: number;
  plays: number | null;
  weighted_engagement: number;
  delta_we_12h: number;
  velocity_per_hour: number;
  norm_velocity_score: number;
  outlier_score: number;
}

export interface ContentDetail extends ContentCard {
  body_text: string | null;
  hashtags: string[];
  media_oss_urls: string[];
  asr_transcript: string | null;
  ai_reject_reason: string | null;
  ai_visual_hook: string | null;
  ai_target_scene: string | null;
  ai_analyzed_at: string | null;
  snapshots: SnapshotPoint[];
}

export interface SeedCreatorOut {
  id: number;
  niche_id: number;
  niche_slug: string;
  platform: string;
  creator_uid: string;
  nickname: string | null;
  avatar_oss_url: string | null;
  profile_url: string | null;
  follower_count: number;
  median_we: number;
  median_updated_at: string | null;
  status: "active" | "candidate" | "paused" | string;
  discovered_from: string;
  created_at: string;
  updated_at: string;
}

export interface CreatorListResponse {
  items: SeedCreatorOut[];
  total: number;
}

export interface CreatorCreatePayload {
  niche_slug: string;
  platform: string;
  creator_uid: string;
  nickname?: string | null;
  profile_url?: string | null;
  follower_count?: number;
  status?: string;
}

export interface CreatorUpdatePayload {
  status?: string;
  nickname?: string | null;
  follower_count?: number;
  median_we?: number;
}

export interface NicheOut {
  id: number;
  slug: string;
  name: string;
  positive_rules: string;
  negative_rules: string;
  platform_keywords: Record<string, string[]>;
  platform_floor_we: Record<string, number>;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface NicheListResponse {
  items: NicheOut[];
}

export interface NicheUpdatePayload {
  name?: string;
  positive_rules?: string;
  negative_rules?: string;
  platform_keywords?: Record<string, string[]>;
  platform_floor_we?: Record<string, number>;
  is_active?: boolean;
}

export interface DigestSection {
  niche_slug: string;
  niche_name: string;
  dashboard_niche_url: string;
  top_items: ContentCard[];
}

export interface DigestLatestResponse {
  batch_id: number | null;
  batch_key: string | null;
  generated_at: string | null;
  dashboard_url: string;
  digest_sent_at: string | null;
  sections: DigestSection[];
  markdown_preview: string;
}
