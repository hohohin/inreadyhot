"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  ImageOff,
  LoaderCircle,
  Radar,
  X,
} from "lucide-react";
import { originLink, platformName, statusNames } from "@/lib/display";
import { resolveMediaUrl } from "@/lib/api";
import type { TeamStatus } from "@/lib/types";

export function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark">
        <Radar size={26} strokeWidth={2.2} />
      </span>
      半日热点雷达
    </span>
  );
}

export function PlatformBadge({ value }: { value: string }) {
  return (
    <span className={"badge platform " + value}>
      <i />
      {platformName(value)}
    </span>
  );
}

export function StatusBadge({ value }: { value: TeamStatus }) {
  return (
    <span className={"badge status " + value}>
      <i />
      {statusNames[value] || value}
    </span>
  );
}

export function SourceLink({ url }: { url: string | null }) {
  const href = originLink(url);
  return href ? (
    <a className="source-link" href={href} target="_blank" rel="noopener noreferrer">
      原文
      <ArrowUpRight size={15} />
    </a>
  ) : null;
}

export function MediaImage({
  url,
  alt,
  sizes = "(max-width: 640px) 95vw, 32vw",
}: {
  url?: string | null;
  alt: string;
  sizes?: string;
}) {
  const src = resolveMediaUrl(url);
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src)
    return (
      <span className="media-placeholder">
        <ImageOff size={23} />
        暂无图片
      </span>
    );
  return <Image src={src} alt={alt} fill unoptimized sizes={sizes} onError={() => setFailed(src)} />;
}

export function Loading({ label = "正在加载…" }: { label?: string }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle className="spin" size={18} />
      {label}
    </div>
  );
}

export function ErrorBox({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="error-box" role="alert">
      <CircleAlert size={17} />
      <span>{message}</span>
      {retry && (
        <button onClick={retry} type="button">
          重试
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Radar size={28} />
      </span>
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function Pagination({
  page,
  total,
  size,
  change,
}: {
  page: number;
  total: number;
  size: number;
  change: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <nav className="pagination" aria-label="分页">
      <span>共 {total} 条</span>
      <button
        className="icon-button"
        disabled={page <= 1}
        aria-label="上一页"
        onClick={() => change(page - 1)}
      >
        <ChevronLeft size={17} />
      </button>
      <b>
        {page} / {pages}
      </b>
      <button
        className="icon-button"
        disabled={page >= pages}
        aria-label="下一页"
        onClick={() => change(page + 1)}
      >
        <ChevronRight size={17} />
      </button>
    </nav>
  );
}

export function Modal({
  title,
  close,
  drawer = false,
  children,
}: {
  title: string;
  close: () => void;
  drawer?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      dialog?.close();
      document.body.style.overflow = overflow;
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={drawer ? "dialog drawer" : "dialog"}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) {
          const r = ref.current!.getBoundingClientRect();
          if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close();
        }
      }}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <button className="icon-button" type="button" aria-label="关闭" onClick={close}>
          <X size={19} />
        </button>
      </div>
      <div className="dialog-body">{children}</div>
    </dialog>
  );
}
