"use client";

import { useCallback, useState, type FormEvent } from "react";
import { Save } from "lucide-react";
import { getNiche, getNiches, updateNiche } from "@/lib/api";
import { errorText, platformKeys, platforms } from "@/lib/display";
import type { NicheOut } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Empty, ErrorBox, Loading, PlatformBadge } from "./ui";

function RuleForm({ item }: { item: NicheOut }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const keywords = { ...item.platform_keywords },
      floors = { ...item.platform_floor_we };
    for (const key of platformKeys) {
      keywords[key] = [
        ...new Set(
          String(data.get(key + "-keywords"))
            .split(/[,，、\n]+/)
            .map((s) => s.trim())
            .filter(Boolean),
        ),
      ];
      const floor = String(data.get(key + "-floor")).trim();
      if (floor) floors[key] = Number(floor);
      else delete floors[key];
    }
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await updateNiche(item.slug, {
        positive_rules: String(data.get("positive")),
        negative_rules: String(data.get("negative")),
        platform_keywords: keywords,
        platform_floor_we: floors,
      });
      setMessage(item.name + "规则已保存");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={save} onChange={() => setMessage("")}>
      <fieldset disabled={busy}>
        <div className="rule-head">
          <h2>{item.name}监测规则</h2>
          <p className="muted">多个关键词可用逗号分隔，WE 为加权互动数。</p>
        </div>
        <div className="keyword-table">
          {platformKeys.map((key) => (
            <div className="keyword-row" key={key}>
              <PlatformBadge value={key} />
              <label>
                <span>监测关键词</span>
                <input
                  name={key + "-keywords"}
                  aria-label={platforms[key] + "监测关键词"}
                  defaultValue={item.platform_keywords[key]?.join("，") || ""}
                />
              </label>
              <label>
                <span>最低 WE</span>
                <input
                  type="number"
                  min="0"
                  step="1"
                  name={key + "-floor"}
                  aria-label={platforms[key] + "最低 WE"}
                  defaultValue={item.platform_floor_we[key] ?? ""}
                  placeholder="未设置"
                />
              </label>
            </div>
          ))}
        </div>
        <div className="form-pair">
          <label>
            AI 正向规则
            <textarea rows={5} name="positive" defaultValue={item.positive_rules} />
          </label>
          <label>
            AI 负向排除规则
            <textarea rows={5} name="negative" defaultValue={item.negative_rules} />
          </label>
        </div>
        {item.slug === "pet_non_food" && (
          <p className="helper">宠物非食品排除范围包括宠粮、冻干、零食与营养品。</p>
        )}
      </fieldset>
      {error && <ErrorBox message={error} />}
      <div className="actions">
        <button className="primary" disabled={busy}>
          <Save size={16} />
          {busy ? "保存中…" : "保存规则"}
        </button>
        <span className="feedback" role="status">
          {message}
        </span>
      </div>
    </form>
  );
}

function RuleDetail({ slug }: { slug: string }) {
  const load = useCallback(() => getNiche(slug), [slug]);
  const { data, error, reload } = useResource(load);
  return error ? (
    <ErrorBox message={error} retry={reload} />
  ) : data ? (
    <RuleForm key={data.slug} item={data} />
  ) : (
    <Loading />
  );
}

export function NicheEditor() {
  const list = useResource(getNiches);
  const [chosen, choose] = useState("");
  const slug = chosen || list.data?.items[0]?.slug || "";
  return (
    <div className="panel padded">
      {list.error ? (
        <ErrorBox message={list.error} retry={list.reload} />
      ) : !list.data ? (
        <Loading />
      ) : !slug ? (
        <Empty title="暂无垂类配置" />
      ) : (
        <>
          <div className="segments">
            {list.data.items.map((item) => (
              <button key={item.slug} aria-pressed={slug === item.slug} onClick={() => choose(item.slug)}>
                {item.name}
              </button>
            ))}
          </div>
          <RuleDetail key={slug} slug={slug} />
        </>
      )}
    </div>
  );
}
