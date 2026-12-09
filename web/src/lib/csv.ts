import { contentName, niches, platformName, statusNames } from "./display";
import type { ContentCard } from "./types";

function cell(value: string | number | null, textId = false) {
  let text = String(value ?? "");
  // Excel treats long digit strings as numbers even inside CSV quotes.
  if (typeof value === "string" && /^\s*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
  else if (textId) text = "\t" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}

export function workspaceCsv(items: ContentCard[]) {
  const rows = [
    [
      "内容ID",
      "平台",
      "垂类",
      "形态",
      "细分品名",
      "标题",
      "AI看点",
      "WE",
      "12h增量",
      "黑马倍数",
      "协作状态",
      "负责人",
      "备注",
      "原链接",
    ].join(","),
  ];
  for (const item of items) {
    const fields = [
      item.content_id,
      platformName(item.platform),
      item.niche_slugs.map((s) => niches[s] || s).join(" / "),
      contentName(item.content_type),
      item.ai_product_type,
      item.title,
      item.ai_summary,
      item.latest_we,
      item.latest_delta_we_12h,
      item.latest_outlier,
      statusNames[item.annotation.status],
      item.annotation.assignee,
      item.annotation.note,
      item.origin_url,
    ];
    rows.push(fields.map((value, index) => cell(value, index === 0)).join(","));
  }
  return "\uFEFF" + rows.join("\r\n");
}

export function downloadWorkspace(items: ContentCard[]) {
  const url = URL.createObjectURL(new Blob([workspaceCsv(items)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "团队选题协作池.csv";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
