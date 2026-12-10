"use client";

import * as React from "react";
import { FileWarning, Loader2 } from "lucide-react";
import { fetchDocumentBlob } from "@/lib/api";

export function PdfViewer({ documentId }: { documentId: string }) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = React.useState<string | null>(null);
  const [pages, setPages] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;
    const container = containerRef.current;

    (async () => {
      if (!container) return;
      setStatus("loading");
      setError(null);
      container.replaceChildren();
      try {
        const blob = await fetchDocumentBlob(documentId);
        if (cancelled) return;
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
        const data = new Uint8Array(await blob.arrayBuffer());
        const pdf = await pdfjs.getDocument({ data }).promise;
        if (cancelled) return;
        setPages(pdf.numPages);
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
          if (cancelled) break;
          const page = await pdf.getPage(pageNumber);
          const viewport = page.getViewport({ scale: 1.35 });
          const wrapper = document.createElement("div");
          wrapper.className = "relative overflow-hidden rounded-lg border border-border bg-white shadow-sm";
          const canvas = document.createElement("canvas");
          canvas.width = Math.floor(viewport.width * ratio);
          canvas.height = Math.floor(viewport.height * ratio);
          canvas.style.width = "100%";
          canvas.style.height = "auto";
          canvas.className = "block";
          const context = canvas.getContext("2d");
          if (!context) continue;
          context.scale(ratio, ratio);
          wrapper.appendChild(canvas);
          const label = document.createElement("span");
          label.className =
            "absolute right-2 top-2 rounded bg-slate-900/70 px-2 py-0.5 text-[10px] font-semibold text-white";
          label.textContent = `Page ${pageNumber}`;
          wrapper.appendChild(label);
          container.appendChild(wrapper);
          await page.render({ canvas, canvasContext: context, viewport }).promise;
        }
        if (!cancelled) setStatus("ready");
      } catch (caught) {
        if (cancelled) return;
        setStatus("error");
        setError(caught instanceof Error ? caught.message : "The PDF could not be rendered.");
      }
    })();

    return () => {
      cancelled = true;
      if (container) container.replaceChildren();
    };
  }, [documentId]);

  return (
    <div>
      {status === "loading" ? (
        <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-muted/30 text-sm text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-indigo-500" />
          Rendering source PDF…
        </div>
      ) : null}
      {status === "error" ? (
        <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-red-200 bg-red-50/50 px-6 text-center text-sm text-red-700">
          <FileWarning className="h-7 w-7" />
          <p className="font-medium">Preview unavailable</p>
          <p className="max-w-md text-xs">{error}</p>
        </div>
      ) : null}
      {status === "ready" ? (
        <p className="mb-2 text-[11px] text-muted-foreground">
          {pages} page{pages === 1 ? "" : "s"} rendered with PDF.js · text extraction is what the retrieval pipeline indexes.
        </p>
      ) : null}
      <div ref={containerRef} className="max-h-[70vh] space-y-3 overflow-y-auto pr-1 scrollbar-thin" />
    </div>
  );
}
