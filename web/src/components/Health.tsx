"use client";

import { useEffect, useState } from "react";
import { Clock3, FileText, Play, RefreshCw } from "lucide-react";
import { getBatches, getLatestDigest, triggerBatch } from "@/lib/api";
import { dateText, errorText, numberText, platformKeys, platforms } from "@/lib/display";
import { aiMetrics, batchStatus, platformMetrics } from "@/lib/stats";
import { useResource } from "@/lib/use-resource";
import { Empty, ErrorBox, Loading, PlatformBadge } from "./ui";

function BatchBadge({ status }: { status: string }) {
  return (
    <span className={"badge status " + status}>
      <i />
      {batchStatus(status)}
    </span>
  );
}

export function Health() {
  const batches = useResource(getBatches),
    digest = useResource(getLatestDigest);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const latest =
    batches.data?.items.find((b) => b.id === batches.data?.latest_batch_id) || batches.data?.items[0];
  const ai = aiMetrics(latest?.ai_stats);
  const { reload: reloadBatches } = batches,
    { reload: reloadDigest } = digest;
  useEffect(() => {
    if (latest?.status !== "running") return;
    const timer = window.setTimeout(() => {
      reloadBatches();
      reloadDigest();
    }, 30000);
    return () => clearTimeout(timer);
  }, [latest, reloadBatches, reloadDigest]);
  async function trigger() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await triggerBatch();
      setMessage(`已触发批次 ${result.batch_key} · ${batchStatus(result.status)}`);
      reloadBatches();
      reloadDigest();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header className="page-head">
        <div>
          <h1>批次健康监控</h1>
          <p>查看近 14 天半日采集、AI 研判与战报推送情况。</p>
        </div>
        <div className="row">
          <button
            className="icon-button"
            aria-label="刷新监控"
            onClick={() => {
              reloadBatches();
              reloadDigest();
            }}
          >
            <RefreshCw size={16} />
          </button>
          <button className="primary" disabled={busy} onClick={trigger}>
            <Play size={15} />
            {busy ? "触发中…" : "立即触发半日采集"}
          </button>
        </div>
      </header>
      {error && <ErrorBox message={error} />}{" "}
      {message && (
        <p className="inline-feedback" role="status">
          {message}
        </p>
      )}
      {batches.error ? (
        <ErrorBox message={batches.error} retry={reloadBatches} />
      ) : !batches.data ? (
        <Loading />
      ) : !latest ? (
        <Empty title="暂无半日采集批次" />
      ) : (
        <>
          <div className="section-line health-title">
            <div className="row">
              <h2>最新批次</h2>
              <BatchBadge status={latest.status} />
            </div>
            <span className="muted row">
              <Clock3 size={15} />
              {dateText(latest.scheduled_at)}
            </span>
          </div>
          <div className="health-grid">
            {platformKeys.map((key) => {
              const m = platformMetrics(latest.platform_stats[key]);
              return (
                <article className="stat-card" key={key}>
                  <div className="section-line">
                    <PlatformBadge value={key} />
                    <small>{m.status}</small>
                  </div>
                  <div className="big-stat">
                    {numberText(m.fetched)}
                    <small> 条抓取</small>
                  </div>
                  <div className="stat-foot">
                    <span>耗时 {m.duration}</span>
                    <span>API 调用 {numberText(m.calls)}</span>
                  </div>
                  {m.errors && <p className="stat-error">{m.errors}</p>}
                </article>
              );
            })}
          </div>
          <section className="funnel panel">
            <h2>AI 研判漏斗</h2>
            <dl>
              {[
                ["入漏斗", numberText(ai.input)],
                ["去噪通过", numberText(ai.passed)],
                ["通过率", ai.rate],
                ["Token 消耗", numberText(ai.tokens)],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="panel">
            <div className="panel-tools">
              <h2>半日批次历史</h2>
              <span className="muted">{batches.data.items.length} 个批次</span>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "批次 / 调度时间",
                      "运行状态",
                      ...platformKeys.map((k) => platforms[k]),
                      "AI 通过率",
                      "战报推送",
                    ].map((name) => (
                      <th key={name}>{name}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {batches.data.items.map((b) => (
                    <tr key={b.id}>
                      <td>
                        <strong className="batch-key">{b.batch_key}</strong>
                        <small>{dateText(b.scheduled_at)}</small>
                      </td>
                      <td>
                        <BatchBadge status={b.status} />
                      </td>
                      {platformKeys.map((p) => (
                        <td key={p}>{numberText(platformMetrics(b.platform_stats[p]).fetched)}</td>
                      ))}
                      <td>{aiMetrics(b.ai_stats).rate}</td>
                      <td>
                        {b.digest_sent_at ? (
                          <>
                            <span className="positive">已推送</span>
                            <small>{dateText(b.digest_sent_at)}</small>
                          </>
                        ) : (
                          "未推送"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
      <section className="digest panel">
        <details>
          <summary>
            <FileText size={17} />
            最新战报预览
          </summary>
          {digest.error ? (
            <ErrorBox message={digest.error} retry={reloadDigest} />
          ) : !digest.data ? (
            <Loading />
          ) : (
            <>
              <p className="muted">
                {digest.data.batch_key} · {dateText(digest.data.generated_at)}
              </p>
              <pre>{digest.data.markdown_preview || "暂无战报"}</pre>
            </>
          )}
        </details>
      </section>
    </>
  );
}
