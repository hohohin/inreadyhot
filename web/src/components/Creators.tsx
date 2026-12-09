"use client";

import { useCallback, useState, type FormEvent } from "react";
import { Check, Plus } from "lucide-react";
import { approveCreator, createCreator, getCreators, updateCreator } from "@/lib/api";
import { errorText, niches, numberText, platformKeys, platforms } from "@/lib/display";
import type { SeedCreatorOut } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Empty, ErrorBox, Loading, Modal, PlatformBadge } from "./ui";

function NicheOptions() {
  return Object.entries(niches).map(([s, name]) => (
    <option key={s} value={s}>
      {name}
    </option>
  ));
}
function PlatformOptions() {
  return platformKeys.map((p) => (
    <option key={p} value={p}>
      {platforms[p]}
    </option>
  ));
}
function NewCreator({
  close,
  created,
  niche,
  platform,
}: {
  close: () => void;
  created: () => void;
  niche: string;
  platform: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    const values = new FormData(e.currentTarget);
    const field = (name: string) => String(values.get(name) || "").trim();
    if (!field("uid")) {
      setError("请输入博主 UID");
      return;
    }
    setBusy(true);
    try {
      await createCreator({
        niche_slug: field("niche"),
        platform: field("platform"),
        creator_uid: field("uid"),
        nickname: field("nickname") || null,
        profile_url: field("profile") || null,
        follower_count: Number(field("followers")),
        status: "active",
      });
      created();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <Modal
      title="新增种子博主"
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={save}>
        <fieldset className="stack" disabled={busy}>
          <div className="form-pair">
            <label>
              所属垂类
              <select name="niche" defaultValue={niche || "jewelry"}>
                <NicheOptions />
              </select>
            </label>
            <label>
              平台
              <select name="platform" defaultValue={platform || "douyin"}>
                <PlatformOptions />
              </select>
            </label>
          </div>
          <label>
            博主 UID
            <input
              name="uid"
              type="text"
              required
              maxLength={128}
              autoComplete="off"
              placeholder="输入完整平台账号 ID"
            />
          </label>
          <label>
            昵称
            <input name="nickname" maxLength={128} />
          </label>
          <label>
            主页链接
            <input name="profile" type="url" pattern="https?://.+" placeholder="https://" />
          </label>
          <label>
            粉丝数
            <input name="followers" type="number" min="0" step="1" defaultValue={0} />
          </label>
        </fieldset>
        {error && <ErrorBox message={error} />}
        <div className="actions">
          <button className="primary" disabled={busy}>
            {busy ? "添加中…" : "添加博主"}
          </button>
          <button className="secondary" type="button" disabled={busy} onClick={close}>
            取消
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function Creators({ candidate }: { candidate: boolean }) {
  const [pool, setPool] = useState("active");
  const [niche, setNiche] = useState("");
  const [platform, setPlatform] = useState("");
  const [add, setAdd] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const status = candidate ? "candidate" : pool;
  const load = useCallback(() => getCreators({ status, platform, niche }), [status, platform, niche]);
  const list = useResource(load);
  async function move(item: SeedCreatorOut, target: "approve" | "active" | "paused") {
    setError("");
    setMessage("");
    setBusy(item.id);
    try {
      if (target === "approve") await approveCreator(item.id);
      else await updateCreator(item.id, { status: target });
      setMessage((item.nickname || item.creator_uid) + (target === "paused" ? "已暂停" : "已进入正式种子池"));
      list.reload();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <section className="panel">
      <div className="panel-tools">
        <div className="row">
          {candidate ? (
            <h2>候选审核队列</h2>
          ) : (
            <div className="segments">
              {[
                ["active", "正式种子"],
                ["paused", "已暂停"],
              ].map(([key, name]) => (
                <button key={key} aria-pressed={pool === key} onClick={() => setPool(key)}>
                  {name}
                </button>
              ))}
            </div>
          )}
          <select aria-label="博主平台" value={platform} onChange={(e) => setPlatform(e.target.value)}>
            <option value="">全部平台</option>
            <PlatformOptions />
          </select>
          <select aria-label="博主垂类" value={niche} onChange={(e) => setNiche(e.target.value)}>
            <option value="">全部垂类</option>
            <NicheOptions />
          </select>
        </div>
        {!candidate && (
          <button className="primary" onClick={() => setAdd(true)}>
            <Plus size={16} />
            新增种子博主
          </button>
        )}
      </div>
      {error && <ErrorBox message={error} />}
      {message && (
        <p className="inline-feedback" role="status">
          <Check size={16} />
          {message}
        </p>
      )}
      {list.error ? (
        <ErrorBox message={list.error} retry={list.reload} />
      ) : !list.data ? (
        <Loading />
      ) : !list.data.items.length ? (
        <Empty title={candidate ? "暂无待审核的黑马候选博主" : "当前筛选下暂无博主"} />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {["博主 / UID", "平台", "垂类", "粉丝数", "中位互动 WE", "发现来源", "操作"].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.nickname || "未命名博主"}</strong>
                    <small>{item.creator_uid}</small>
                  </td>
                  <td>
                    <PlatformBadge value={item.platform} />
                  </td>
                  <td>{niches[item.niche_slug] || item.niche_slug}</td>
                  <td>{numberText(item.follower_count)}</td>
                  <td>{numberText(item.median_we)}</td>
                  <td>
                    {{ auto_radar: "自动发现", manual: "手动添加", seed: "初始种子" }[item.discovered_from] ||
                      item.discovered_from}
                  </td>
                  <td>
                    <div className="row">
                      {candidate && (
                        <button
                          disabled={busy !== null}
                          className="tiny-primary"
                          onClick={() => move(item, "approve")}
                        >
                          通过入池
                        </button>
                      )}
                      <button
                        className="tiny-button"
                        disabled={busy !== null}
                        onClick={() => move(item, status === "paused" ? "active" : "paused")}
                      >
                        {status === "paused" ? "恢复" : "暂停"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {add && (
        <NewCreator
          close={() => setAdd(false)}
          niche={niche}
          platform={platform}
          created={() => {
            setAdd(false);
            setPool("active");
            setMessage("种子博主已添加");
            list.reload();
          }}
        />
      )}
    </section>
  );
}
