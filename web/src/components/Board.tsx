"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Clock3, Telescope, TrendingUp } from "lucide-react";
import { getBatches, getContents } from "@/lib/api";
import { platformKeys } from "@/lib/display";
import { useResource } from "@/lib/use-resource";
import type { ContentType } from "@/lib/types";
import { ContentCard } from "./ContentCard";
import { ContentDrawer } from "./ContentDrawer";
import { FilterBar } from "./FilterBar";
import { Empty, ErrorBox, Loading, Pagination } from "./ui";

const pageSize = 24;
export function Board() {
  const params = useSearchParams();
  const batches = useResource(getBatches);
  const batch = params.get("batch") || params.get("batch_id") || "";
  const latest = batches.data?.latest_batch_id;
  const batchId = batch
    ? batches.data?.items.find((b) => b.batch_key === batch)?.id ||
      (/^[1-9]\d*$/.test(batch) ? Number(batch) : undefined)
    : (latest ?? undefined);
  const niche = params.get("niche") || "";
  const platformParam = params.get("platforms") || "";
  const selected = platformKeys.filter((p) => platformParam.split(",").includes(p));
  const platforms = selected.join(",");
  const rawType = params.get("content_type");
  const type: ContentType | undefined = rawType === "video" || rawType === "image_post" ? rawType : undefined;
  const board = params.get("board_type") === "outlier" ? "outlier" : "trending";
  const q = params.get("q") || "";
  const pageParam = Number(params.get("page"));
  const page = Number.isSafeInteger(pageParam) && pageParam > 0 ? pageParam : 1;
  const [id, setId] = useState<number | null>(null);
  const fetchList = useCallback(
    () =>
      getContents({
        batch_id: batchId,
        niche,
        platforms,
        content_type: type,
        board_type: board,
        q,
        page,
        page_size: pageSize,
      }),
    [batchId, niche, platforms, type, board, q, page],
  );
  const invalidBatch = !!batch && !batchId;
  const list = useResource(batches.data && !invalidBatch ? fetchList : null);
  useEffect(() => {
    const url = new URL(location.href);
    const initial = url.searchParams.get("batch_id") || latest;
    if (!url.searchParams.get("batch") && initial) {
      url.searchParams.set("batch", String(initial));
      url.searchParams.delete("batch_id");
      window.history.replaceState(null, "", url);
    }
  }, [batch, latest]);
  function change(key: string, value: string) {
    const url = new URL(location.href);
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
    if (key !== "page") url.searchParams.delete("page");
    window.history.pushState(null, "", url);
  }
  return (
    <>
      <section className="board-banner">
        <div>
          <div className="banner-period">
            <Clock3 size={14} />
            半日监测 · 北京时间
          </div>
          <h1>半日热点双榜</h1>
          <p>追踪四平台起量内容，发现值得跟进的选题。</p>
        </div>
        <div className="banner-scope" aria-hidden="true">
          <div />
          <i />
          <b />
        </div>
      </section>
      <FilterBar
        batches={batches.data?.items || []}
        batch={batchId ? String(batchId) : batch}
        niche={niche}
        selected={selected}
        type={type || ""}
        q={q}
        change={change}
      />
      <section aria-label="榜单结果">
        <div className="results-head">
          <div className="board-tabs">
            <button aria-pressed={board === "trending"} onClick={() => change("board_type", "trending")}>
              <TrendingUp size={18} />
              半日飙升榜
            </button>
            <button aria-pressed={board === "outlier"} onClick={() => change("board_type", "outlier")}>
              <Telescope size={18} />
              破圈黑马榜
            </button>
          </div>
          {list.data && (
            <span className="muted">
              共 <b>{list.data.total}</b> 条内容
            </span>
          )}
        </div>
        {batches.error ? (
          <ErrorBox message={batches.error} retry={batches.reload} />
        ) : batches.loading ? (
          <Loading />
        ) : invalidBatch ? (
          <Empty title="未找到此批次">请选择其他采集批次。</Empty>
        ) : list.error ? (
          <ErrorBox message={list.error} retry={list.reload} />
        ) : !list.data ? (
          <Loading />
        ) : (
          <>
            {list.data.items.length ? (
              <div className="content-grid">
                {list.data.items.map((item) => (
                  <ContentCard key={item.id} item={item} open={() => setId(item.id)} />
                ))}
              </div>
            ) : (
              <Empty title={list.data.empty_hint || "本半日该领域无明显起量内容"}>
                可切换批次或放宽平台筛选。
              </Empty>
            )}
            <Pagination
              total={list.data.total}
              size={list.data.page_size}
              page={page}
              change={(p) => change("page", String(p))}
            />
          </>
        )}
      </section>
      {id !== null && (
        <ContentDrawer
          key={id}
          id={id}
          close={() => setId(null)}
          saved={(annotation) =>
            list.update((data) => ({
              ...data,
              items: data.items.map((item) => (item.id === id ? { ...item, annotation } : item)),
            }))
          }
        />
      )}
    </>
  );
}
