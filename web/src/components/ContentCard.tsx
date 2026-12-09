"use client";

import { Layers, Sparkles, UserRound } from "lucide-react";
import type { ContentCard as Content } from "@/lib/types";
import { contentName, niches, numberText } from "@/lib/display";
import { MediaImage, PlatformBadge, SourceLink, StatusBadge } from "./ui";

export function ContentCard({ item, open }: { item: Content; open: () => void }) {
  const title = item.title || item.ai_product_type || "未命名内容";
  return (
    <article className="content-card">
      <div className="card-image">
        <MediaImage url={item.cover_oss_url} alt={title} />
        <span className="media-kind">
          <Layers size={13} />
          {item.platform === "xiaohongshu" && item.content_type === "image_post"
            ? `图文 · ${item.media_count}图`
            : contentName(item.content_type)}
        </span>
      </div>
      <div className="card-body">
        <div className="row tags">
          <PlatformBadge value={item.platform} />
          {item.ai_product_type && (
            <span className="product-tag" title={item.ai_product_type}>
              {item.ai_product_type}
            </span>
          )}
        </div>
        <h3>
          <button className="card-opener" onClick={open}>
            {title}
          </button>
        </h3>
        <div className="card-byline">
          {item.creator_nickname || item.creator_uid}
          <span> · {item.niche_slugs.map((s) => niches[s] || s).join(" / ")}</span>
        </div>
        <dl className="card-metrics">
          <div>
            <dt>12h WE 增量</dt>
            <dd className="positive">
              {item.latest_delta_we_12h > 0 ? "+" : ""}
              {numberText(item.latest_delta_we_12h)}
            </dd>
          </div>
          <div>
            <dt>半日流速 / h</dt>
            <dd>{numberText(item.latest_velocity)}</dd>
          </div>
          <div>
            <dt>黑马倍数</dt>
            <dd>{numberText(item.latest_outlier)}×</dd>
          </div>
          <div>
            <dt>归一化分</dt>
            <dd>{numberText(item.latest_norm_score)}</dd>
          </div>
        </dl>
        <div className="card-summary" title={item.ai_summary || undefined}>
          <Sparkles size={15} />
          <p>{item.ai_summary || "暂无 AI 看点"}</p>
        </div>
      </div>
      <footer className="card-foot">
        <StatusBadge value={item.annotation.status} />
        {item.annotation.assignee && (
          <span className="assignee">
            <UserRound size={12} />
            {item.annotation.assignee}
          </span>
        )}
        <SourceLink url={item.origin_url} />
      </footer>
    </article>
  );
}
