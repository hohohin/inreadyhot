import type { Platform, TeamStatus } from "./types";

export const platforms: Record<Platform, string> = {
  douyin: "抖音",
  xiaohongshu: "小红书",
  wechat_channels: "微信视频号",
  tiktok: "TikTok",
};
export const platformKeys = Object.keys(platforms) as Platform[];
export const niches: Record<string, string> = {
  jewelry: "首饰",
  aroma: "香薰",
  pet_non_food: "宠物用品（非食品）",
};
export const statusNames: Record<TeamStatus, string> = {
  new: "待看",
  reviewing: "待拆解",
  selected: "确认跟拍",
  produced: "已复刻",
  ignored: "已忽略",
};
export const platformName = (value: string) => platforms[value as Platform] || value;
export const contentName = (value: string) => ({ image_post: "图文笔记", video: "短视频" })[value] || value;
export const numberText = (value: number | null | undefined) =>
  value == null ? "—" : value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
const dateFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});
export function dateText(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : dateFormat.format(date);
}
export const errorText = (error: unknown) => (error instanceof Error ? error.message : "请求失败，请重试。");
export function originLink(url: string | null) {
  return url && /^https?:\/\//i.test(url) ? url : undefined;
}
