"use client";

import { useState, type FormEvent } from "react";
import { CalendarDays, Flower2, Gem, LayoutGrid, PawPrint, Search } from "lucide-react";
import { dateText, niches, platformKeys, platforms } from "@/lib/display";
import type { BatchSummary, Platform } from "@/lib/types";

const nicheIcons = [LayoutGrid, Gem, Flower2, PawPrint];
export type ChangeFilter = (key: string, value: string) => void;

function SearchBox({ initial, change }: { initial: string; change: (text: string) => void }) {
  const [value, setValue] = useState(initial);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change(value.trim());
  };
  return (
    <form className="search-box" role="search" onSubmit={submit}>
      <input
        type="search"
        aria-label="搜索标题或关键词"
        placeholder="搜索标题或关键词"
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <button type="submit" title="搜索" aria-label="搜索">
        <Search size={16} />
      </button>
    </form>
  );
}

export function FilterBar({
  batches,
  batch,
  niche,
  selected,
  type,
  q,
  change,
}: {
  batches: BatchSummary[];
  batch: string;
  niche: string;
  selected: Platform[];
  type: string;
  q: string;
  change: ChangeFilter;
}) {
  return (
    <section className="filter-panel" aria-label="榜单筛选">
      <div className="filter-first">
        <div className="niche-tabs">
          {["", ...Object.keys(niches)].map((slug, i) => {
            const Icon = nicheIcons[i];
            return (
              <button key={slug} aria-pressed={niche === slug} onClick={() => change("niche", slug)}>
                <Icon size={15} />
                {niches[slug] || "全部"}
              </button>
            );
          })}
        </div>
        <label className="batch-select">
          <CalendarDays size={16} />
          <span className="sr-only">采集批次</span>
          <select value={batch} onChange={(e) => change("batch", e.target.value)}>
            {!batches.some((b) => String(b.id) === batch) && (
              <option value={batch}>{batch || "最新批次"}</option>
            )}
            {batches.map((b) => (
              <option value={b.id} key={b.id}>
                {dateText(b.scheduled_at)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="filter-second">
        <div className="platform-filters">
          <span className="muted">平台</span>
          {platformKeys.map((p) => (
            <button
              key={p}
              className={"platform-toggle " + p}
              aria-pressed={selected.includes(p)}
              onClick={() =>
                change(
                  "platforms",
                  (selected.includes(p) ? selected.filter((s) => s !== p) : [...selected, p]).join(","),
                )
              }
            >
              <i />
              {platforms[p]}
            </button>
          ))}
        </div>
        <select aria-label="内容形态" value={type} onChange={(e) => change("content_type", e.target.value)}>
          <option value="">全部形态</option>
          <option value="video">短视频</option>
          <option value="image_post">图文笔记</option>
        </select>
        <SearchBox key={q} initial={q} change={(v) => change("q", v)} />
      </div>
    </section>
  );
}
