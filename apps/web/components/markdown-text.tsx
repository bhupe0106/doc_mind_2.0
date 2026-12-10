import * as React from "react";

function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const parts = text.split(/(\*\*[^*]+\*\*|_[^_]+_)/g);
  parts.forEach((part, index) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      nodes.push(<strong key={`${keyPrefix}-b-${index}`}>{part.slice(2, -2)}</strong>);
    } else if (part.startsWith("_") && part.endsWith("_") && part.length > 2) {
      nodes.push(<em key={`${keyPrefix}-i-${index}`}>{part.slice(1, -1)}</em>);
    } else if (part) {
      nodes.push(part);
    }
  });
  return nodes;
}

function splitRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

function isSeparatorRow(line: string): boolean {
  const cells = splitRow(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell));
}

export function MarkdownText({ content, className }: { content: string; className?: string }) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let list: string[] = [];
  let ordered = false;

  const flushList = () => {
    if (!list.length) return;
    const items = list.map((item, index) => (
      <li key={`li-${index}`} className="ml-1">{renderInline(item, `li-${index}`)}</li>
    ));
    blocks.push(
      ordered ? (
        <ol key={`list-${blocks.length}`} className="my-2 list-decimal space-y-1 pl-5 text-sm">{items}</ol>
      ) : (
        <ul key={`list-${blocks.length}`} className="my-2 list-disc space-y-1 pl-5 text-sm">{items}</ul>
      ),
    );
    list = [];
  };

  let index = 0;
  while (index < lines.length) {
    const line = (lines[index] ?? "").trimEnd();

    // Markdown table: a header row followed by a |---|---| separator row.
    if (line.trim().startsWith("|")) {
      const tableLines: string[] = [];
      let cursor = index;
      while (cursor < lines.length && (lines[cursor] ?? "").trim().startsWith("|")) {
        tableLines.push((lines[cursor] ?? "").trim());
        cursor += 1;
      }
      if (tableLines.length >= 2 && isSeparatorRow(tableLines[1] ?? "")) {
        flushList();
        const header = splitRow(tableLines[0] ?? "");
        const body = tableLines.slice(2).map(splitRow);
        blocks.push(
          <div key={`table-${index}`} className="my-3 overflow-x-auto rounded-lg border border-border">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-muted/60 text-[11px] uppercase tracking-wide text-muted-foreground">
                <tr>
                  {header.map((cell, cellIndex) => (
                    <th key={`th-${cellIndex}`} className="border-b border-border px-3 py-2 font-semibold">
                      {renderInline(cell, `th-${cellIndex}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {body.map((row, rowIndex) => (
                  <tr key={`tr-${rowIndex}`}>
                    {row.map((cell, cellIndex) => (
                      <td key={`td-${rowIndex}-${cellIndex}`} className="px-3 py-2 align-top">
                        {renderInline(cell, `td-${rowIndex}-${cellIndex}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>,
        );
        index = cursor;
        continue;
      }
    }

    if (!line.trim()) {
      flushList();
      index += 1;
      continue;
    }
    const heading = /^(#{1,4})\s+(.+)$/.exec(line);
    if (heading) {
      flushList();
      const level = heading[1]?.length ?? 1;
      const text = heading[2] ?? "";
      const classes =
        level <= 1
          ? "mt-4 text-lg font-bold"
          : level === 2
            ? "mt-4 text-base font-bold"
            : "mt-3 text-sm font-semibold";
      blocks.push(
        <p key={`h-${index}`} className={classes}>
          {renderInline(text, `h-${index}`)}
        </p>,
      );
      index += 1;
      continue;
    }
    const bullet = /^\s*[-*•]\s+(.+)$/.exec(line);
    if (bullet) {
      if (ordered) flushList();
      ordered = false;
      list.push(bullet[1] ?? "");
      index += 1;
      continue;
    }
    const numbered = /^\s*\d+[.)]\s+(.+)$/.exec(line);
    if (numbered) {
      if (!ordered) flushList();
      ordered = true;
      list.push(numbered[1] ?? "");
      index += 1;
      continue;
    }
    flushList();
    blocks.push(
      <p key={`p-${index}`} className="my-1.5 text-sm leading-6">
        {renderInline(line, `p-${index}`)}
      </p>,
    );
    index += 1;
  }
  flushList();

  return <div className={className ?? "text-slate-700"}>{blocks}</div>;
}
