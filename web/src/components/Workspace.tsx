"use client";

import { useCallback, useState } from "react";
import { Download, Search } from "lucide-react";
import { getContents } from "@/lib/api";
import { downloadWorkspace } from "@/lib/csv";
import { errorText, niches, numberText, statusNames } from "@/lib/display";
import type { ContentCard, TeamStatus } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { ContentDrawer } from "./ContentDrawer";
import { Empty, ErrorBox, Loading, Pagination, PlatformBadge, StatusBadge } from "./ui";

const flow: TeamStatus[] = ["reviewing", "selected", "produced"];
const pageSize = 24;
export function Workspace() {
  const [status, setStatus] = useState("");
  const [niche, setNiche] = useState("");
  const [assignee, setAssignee] = useState("");
  const [draft, setDraft] = useState("");
  const [page, setPage] = useState(1);
  const [id, open] = useState<number | null>(null);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const team_status = status || flow.join(",");
  const load = useCallback(
    () => getContents({ team_status, assignee, niche, page, page_size: pageSize }),
    [team_status, assignee, niche, page],
  );
  const list = useResource(load);
  async function exportAll() {
    setExporting(true);
    setError("");
    try {
      const rows: ContentCard[] = [];
      const seen = new Set<number>();
      for (let p = 1; ; p++) {
        const batch = await getContents({ team_status, assignee, niche, page: p, page_size: 100 });
        for (const item of batch.items) {
          if (!seen.has(item.id)) {
            rows.push(item);
            seen.add(item.id);
          }
        }
        if (!batch.items.length || p * batch.page_size >= batch.total) break;
      }
      downloadWorkspace(rows);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setExporting(false);
    }
  }
  return (
    <>
      <header className="page-head">
        <div>
          <h1>团队选题协作池</h1>
          <p>跟进拆解、跟拍与复刻中的团队选题。</p>
        </div>
        <button className="secondary" disabled={exporting || !list.data?.total} onClick={exportAll}>
          <Download size={16} />
          {exporting ? "导出中…" : "导出 CSV"}
        </button>
      </header>
      {error && <ErrorBox message={error} />}
      <section className="panel">
        <div className="panel-tools">
          <div className="segments">
            {["", ...flow].map((s) => (
              <button
                key={s}
                aria-pressed={status === s}
                onClick={() => {
                  setStatus(s);
                  setPage(1);
                }}
              >
                {s ? statusNames[s as TeamStatus] : "全部流转中"}
              </button>
            ))}
          </div>
          <div className="row">
            <select
              aria-label="协作池垂类"
              value={niche}
              onChange={(e) => {
                setNiche(e.target.value);
                setPage(1);
              }}
            >
              <option value="">全部垂类</option>
              {Object.entries(niches).map(([s, name]) => (
                <option key={s} value={s}>
                  {name}
                </option>
              ))}
            </select>
            <form
              className="search-box"
              onSubmit={(e) => {
                e.preventDefault();
                setAssignee(draft.trim());
                setPage(1);
              }}
            >
              <input
                aria-label="负责人"
                type="search"
                placeholder="搜索负责人"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
              <button aria-label="搜索负责人">
                <Search size={16} />
              </button>
            </form>
          </div>
        </div>
        {list.error ? (
          <ErrorBox message={list.error} retry={list.reload} />
        ) : !list.data ? (
          <Loading />
        ) : (
          <>
            {list.data.items.length ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      {["选题内容", "平台 / 垂类", "12h WE 增量", "协作状态", "负责人", "备注"].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {list.data.items.map((item) => (
                      <tr key={item.id} className="click-row" onClick={() => open(item.id)}>
                        <td>
                          <button
                            className="table-title"
                            onClick={(e) => {
                              e.stopPropagation();
                              open(item.id);
                            }}
                          >
                            {item.title || "未命名内容"}
                          </button>
                          <small>{item.ai_product_type || item.creator_nickname}</small>
                        </td>
                        <td>
                          <PlatformBadge value={item.platform} />
                          <small>{item.niche_slugs.map((s) => niches[s] || s).join(" / ")}</small>
                        </td>
                        <td className="numeric">{numberText(item.latest_delta_we_12h)}</td>
                        <td>
                          <StatusBadge value={item.annotation.status} />
                        </td>
                        <td>{item.annotation.assignee || "未指派"}</td>
                        <td className="note-cell">{item.annotation.note || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty title="暂无符合条件的协作选题">可调整筛选条件，或在热点双榜中标注内容。</Empty>
            )}
            <Pagination page={page} size={list.data.page_size} total={list.data.total} change={setPage} />
          </>
        )}
      </section>
      {id !== null && (
        <ContentDrawer
          key={id}
          id={id}
          close={() => open(null)}
          saved={(annotation) => {
            if (
              page > 1 &&
              list.data?.items.length === 1 &&
              (!team_status.split(",").includes(annotation.status) ||
                (assignee && assignee !== annotation.assignee))
            )
              setPage(page - 1);
            list.reload();
          }}
        />
      )}
    </>
  );
}
