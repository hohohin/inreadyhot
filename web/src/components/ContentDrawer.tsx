"use client";

import dynamic from "next/dynamic";
import { useCallback, useState, type FormEvent } from "react";
import { ChartNoAxesCombined, ChevronLeft, ChevronRight, Save, Sparkles, UsersRound } from "lucide-react";
import { getContentDetail, updateAnnotation } from "@/lib/api";
import { dateText, errorText, statusNames } from "@/lib/display";
import type { AnnotationSummary, ContentDetail, TeamStatus } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { ErrorBox, Loading, MediaImage, Modal, PlatformBadge, SourceLink } from "./ui";

const GrowthChart = dynamic(() => import("./GrowthChart").then((m) => m.GrowthChart), {
  loading: () => <Loading label="正在加载曲线…" />,
});
type SaveHandler = (value: AnnotationSummary) => void;

function Gallery({ item }: { item: ContentDetail }) {
  const [index, select] = useState(0);
  const media =
    item.platform === "xiaohongshu" && item.content_type === "image_post" && item.media_oss_urls.length
      ? item.media_oss_urls
      : [item.cover_oss_url];
  return (
    <div className="gallery">
      <div className="gallery-stage">
        <MediaImage
          url={media[index]}
          alt={`${item.title || "内容封面"} · 第 ${index + 1} 张`}
          sizes="(max-width: 640px) 100vw, 600px"
        />
        {media.length > 1 && (
          <>
            <button
              className="gallery-prev"
              aria-label="上一张"
              onClick={() => select((index - 1 + media.length) % media.length)}
            >
              <ChevronLeft />
            </button>
            <button
              className="gallery-next"
              aria-label="下一张"
              onClick={() => select((index + 1) % media.length)}
            >
              <ChevronRight />
            </button>
            <small>
              {index + 1} / {media.length}
            </small>
          </>
        )}
      </div>
      {media.length > 1 && (
        <div className="thumbs">
          {media.map((src, i) => (
            <button
              key={i}
              aria-pressed={index === i}
              aria-label={`查看第 ${i + 1} 张`}
              onClick={() => select(i)}
            >
              <MediaImage url={src} alt="" sizes="56px" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function AnnotationForm({ item, saved }: { item: ContentDetail; saved: SaveHandler }) {
  const [status, setStatus] = useState<TeamStatus>(item.annotation.status);
  const [assignee, setAssignee] = useState(item.annotation.assignee || "");
  const [note, setNote] = useState(item.annotation.note || "");
  const [last, setLast] = useState(item.annotation);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setSuccess(false);
    try {
      const updated = await updateAnnotation(item.id, {
        status,
        assignee: assignee.trim() || null,
        note: note.trim() || null,
      });
      setLast(updated);
      setSuccess(true);
      saved(updated);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} onChange={() => setSuccess(false)}>
      <fieldset disabled={busy} className="stack">
        <div className="form-pair">
          <label>
            协作状态
            <select value={status} onChange={(e) => setStatus(e.target.value as TeamStatus)}>
              {Object.entries(statusNames).map(([key, name]) => (
                <option value={key} key={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            负责人
            <input
              list="team-members"
              maxLength={64}
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
              placeholder="选择或输入账号"
            />
          </label>
        </div>
        <datalist id="team-members">
          {["admin", "ops1", "ops2"].map((v) => (
            <option key={v} value={v} />
          ))}
        </datalist>
        <label>
          跟拍 / 选品备注
          <textarea
            rows={3}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="记录选品判断或下一步跟拍计划"
          />
        </label>
      </fieldset>
      {error && <ErrorBox message={error} />}
      <div className="actions">
        <button className="primary" disabled={busy}>
          <Save size={16} />
          {busy ? "保存中…" : "保存标注"}
        </button>
        <span className="muted" role="status">
          {success ? "标注已保存" : last.updated_by && `${last.updated_by} · ${dateText(last.updated_at)}`}
        </span>
      </div>
    </form>
  );
}

export function ContentDrawer({ id, close, saved }: { id: number; close: () => void; saved: SaveHandler }) {
  const load = useCallback(() => getContentDetail(id), [id]);
  const { data: item, error, reload } = useResource(load);
  return (
    <Modal title="内容详情" close={close} drawer>
      {error ? (
        <ErrorBox message={error} retry={reload} />
      ) : !item ? (
        <Loading />
      ) : (
        <>
          <Gallery item={item} />
          <section className="detail-section">
            <div className="section-line">
              <PlatformBadge value={item.platform} />
              <SourceLink url={item.origin_url} />
            </div>
            <h2 className="detail-title">{item.title || "未命名内容"}</h2>
            <p className="preserve">{item.body_text || "暂无正文"}</p>
            <div className="tags">
              {item.hashtags.map((tag, i) => (
                <span className="tag" key={i}>
                  #{tag.replace(/^#/, "")}
                </span>
              ))}
            </div>
            <dl className="meta-grid">
              <dt>发布时间</dt>
              <dd>{dateText(item.published_at)}</dd>
              <dt>博主昵称</dt>
              <dd>{item.creator_nickname || "—"}</dd>
              <dt>博主 UID</dt>
              <dd>{item.creator_uid}</dd>
              <dt>内容 ID</dt>
              <dd>{item.content_id}</dd>
            </dl>
          </section>
          <section className="detail-section">
            <h3>
              <ChartNoAxesCombined />
              12 小时成长曲线
            </h3>
            <GrowthChart points={item.snapshots} />
          </section>
          <section className="detail-section">
            <h3>
              <Sparkles />
              AI 卖点拆解
            </h3>
            <p className="insight">{item.ai_summary || "暂无 AI 总结"}</p>
            <dl className="meta-grid">
              <dt>细分品名</dt>
              <dd>{item.ai_product_type || "—"}</dd>
              <dt>前三秒 / 首图钩子</dt>
              <dd>{item.ai_visual_hook || "—"}</dd>
              <dt>核心卖点</dt>
              <dd>
                {item.ai_selling_points.length ? (
                  <ul className="points">
                    {item.ai_selling_points.map((point, i) => (
                      <li key={i}>{point}</li>
                    ))}
                  </ul>
                ) : (
                  "—"
                )}
              </dd>
              <dt>人群与场景</dt>
              <dd>{item.ai_target_scene || "—"}</dd>
            </dl>
            <div className="tags">
              {item.ai_tags.map((tag, i) => (
                <span className="tag" key={i}>
                  {tag}
                </span>
              ))}
            </div>
            {item.asr_transcript && (
              <details>
                <summary>语音转写</summary>
                <p className="preserve">{item.asr_transcript}</p>
              </details>
            )}
            {item.ai_reject_reason && (
              <details>
                <summary>AI 排除原因</summary>
                <p>{item.ai_reject_reason}</p>
              </details>
            )}
          </section>
          <section className="detail-section">
            <h3>
              <UsersRound />
              团队协作标注
            </h3>
            <AnnotationForm item={item} saved={saved} />
          </section>
        </>
      )}
    </Modal>
  );
}
