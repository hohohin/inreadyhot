"use client";

import { useState } from "react";
import { ListChecks, SlidersHorizontal, UsersRound } from "lucide-react";
import { Creators } from "./Creators";
import { NicheEditor } from "./NicheEditor";

const tabs = [
  { key: "rules", name: "垂类规则", icon: SlidersHorizontal },
  { key: "seeds", name: "种子博主池", icon: UsersRound },
  { key: "candidates", name: "黑马候选审核", icon: ListChecks },
];
export function Admin() {
  const [tab, setTab] = useState("rules");
  return (
    <>
      <header className="page-head">
        <div>
          <h1>规则与博主管理</h1>
          <p>维护垂类监测规则与种子博主，审核新发现的黑马账号。</p>
        </div>
      </header>
      <div className="view-tabs">
        {tabs.map(({ key, name, icon: Icon }) => (
          <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>
            <Icon size={17} />
            {name}
          </button>
        ))}
      </div>
      {tab === "rules" ? <NicheEditor /> : <Creators key={tab} candidate={tab === "candidates"} />}
    </>
  );
}
