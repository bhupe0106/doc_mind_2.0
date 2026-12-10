"use client";

import * as React from "react";

const CITATION_RE = /\[([^\]]+)\]\(cite:([0-9a-fA-F-]{36})\)/g;

export function CitationText({
  content,
  onCitation,
  className,
}: {
  content: string;
  onCitation?: (chunkId: string) => void;
  className?: string;
}) {
  const nodes = React.useMemo(() => {
    const result: React.ReactNode[] = [];
    let cursor = 0;
    let match: RegExpExecArray | null;
    const pattern = new RegExp(CITATION_RE.source, "g");
    while ((match = pattern.exec(content)) !== null) {
      if (match.index > cursor) {
        result.push(content.slice(cursor, match.index));
      }
      const label = match[1] ?? "source";
      const chunkId = match[2] ?? "";
      result.push(
        <button
          key={`${chunkId}-${match.index}`}
          type="button"
          data-cite
          onClick={() => onCitation?.(chunkId)}
          className="mx-0.5 inline-flex items-center rounded border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
          title={`Open source: ${label}`}
        >
          {label}
        </button>,
      );
      cursor = match.index + match[0].length;
    }
    if (cursor < content.length) result.push(content.slice(cursor));
    return result;
  }, [content, onCitation]);

  return <div className={className ?? "answer-content"}>{nodes}</div>;
}
