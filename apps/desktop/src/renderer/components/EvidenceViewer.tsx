import React, { useEffect, useRef, useState } from "react";
import * as pdfjsLib from "pdfjs-dist/legacy/build/pdf.mjs";
import pdfjsWorker from "pdfjs-dist/legacy/build/pdf.worker.mjs?url";
import {
  transformBBoxToViewport,
  type ViewportRect
} from "../../shared/coordinates.ts";
import type {
  DocumentDescriptor,
  NormalizedEvidenceItem
} from "../../shared/types.ts";
import {
  IconZoomIn,
  IconZoomOut,
  IconMaximize,
  IconRotate,
  IconChevronLeft,
  IconChevronRight,
  IconDocument,
  IconEye
} from "./Icons.tsx";

// Configure PDF.js worker
if (typeof window !== "undefined" && !pdfjsLib.GlobalWorkerOptions.workerSrc) {
  try {
    pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjsWorker;
  } catch {
    // If worker URL setup fails, fallback to standard execution
  }
}

export interface EvidenceViewerProps {
  document: DocumentDescriptor | null;
  documentBytes: Uint8Array | null;
  evidenceItems: NormalizedEvidenceItem[];
  selectedEvidenceId: string | null;
  activeLiveHighlightId?: string | null;
  completedLiveHighlightIds?: string[];
  onSelectEvidence: (item: NormalizedEvidenceItem) => void;
  onSelectFinding: (ruleId: string) => void;
  targetPage?: number;
}

export const EvidenceViewer: React.FC<EvidenceViewerProps> = ({
  document,
  documentBytes,
  evidenceItems,
  selectedEvidenceId,
  activeLiveHighlightId,
  completedLiveHighlightIds,
  onSelectEvidence,
  onSelectFinding,
  targetPage
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const [pdfDoc, setPdfDoc] = useState<any>(null);
  const [numPages, setNumPages] = useState<number>(1);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [scale, setScale] = useState<number>(1.0);
  const [pageRotation, setPageRotation] = useState<number>(0);
  const [pageSize, setPageSize] = useState<{ width: number; height: number }>({
    width: 0,
    height: 0
  });
  const [viewportDims, setViewportDims] = useState<{ width: number; height: number }>({
    width: 0,
    height: 0
  });
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);

  // Sync targetPage from external prop (e.g. user clicked finding evidence)
  useEffect(() => {
    if (targetPage && targetPage > 0 && targetPage <= numPages && targetPage !== currentPage) {
      setCurrentPage(targetPage);
    }
  }, [targetPage, numPages]);

  // Load document binary
  useEffect(() => {
    let cancelled = false;

    if (!document || !documentBytes) {
      setPdfDoc(null);
      setImageUrl(null);
      setNumPages(1);
      setCurrentPage(1);
      setLoadError(null);
      return;
    }

    if (document.fileType === "pdf") {
      setIsLoading(true);
      setLoadError(null);
      setImageUrl(null);

      const uint8Copy = new Uint8Array(documentBytes);

      const loadingTask = pdfjsLib.getDocument({
        data: uint8Copy,
        cMapUrl: undefined,
        cMapPacked: true
      });

      loadingTask.promise
        .then((doc) => {
          if (!cancelled) {
            setPdfDoc(doc);
            setNumPages(doc.numPages);
            setCurrentPage(targetPage && targetPage <= doc.numPages ? targetPage : 1);
            setIsLoading(false);
          }
        })
        .catch((err) => {
          if (!cancelled) {
            console.error("Failed to load PDF:", err);
            setLoadError(`Failed to load PDF: ${err.message || String(err)}`);
            setIsLoading(false);
          }
        });

      return () => {
        cancelled = true;
        try {
          loadingTask.destroy();
        } catch {
          // Ignore destruction error
        }
      };
    } else {
      // Image document
      setPdfDoc(null);
      setNumPages(1);
      setCurrentPage(1);
      setLoadError(null);

      const blob = new Blob([new Uint8Array(documentBytes) as unknown as BlobPart], {
        type: document.mimeType
      });
      const url = URL.createObjectURL(blob);
      setImageUrl(url);

      return () => {
        URL.revokeObjectURL(url);
      };
    }
  }, [document, documentBytes]);

  // Render PDF page to canvas
  useEffect(() => {
    let renderTask: any = null;
    let isCancelled = false;

    if (!pdfDoc || !canvasRef.current || document?.fileType !== "pdf") {
      return;
    }

    pdfDoc
      .getPage(currentPage)
      .then((page: any) => {
        if (isCancelled) return;

        const effectiveRotation = (page.rotate + pageRotation) % 360;
        const viewport = page.getViewport({ scale, rotation: effectiveRotation });

        const canvas = canvasRef.current;
        if (!canvas) return;

        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        // Use pixel ratio for crisp rendering on high-DPI displays
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;

        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

        setPageSize({ width: page.view[2] - page.view[0], height: page.view[3] - page.view[1] });
        setViewportDims({ width: viewport.width, height: viewport.height });

        renderTask = page.render({
          canvasContext: ctx,
          viewport
        });

        return renderTask.promise;
      })
      .catch((err: any) => {
        if (err?.name !== "RenderingCancelledException") {
          console.warn("PDF render error:", err);
        }
      });

    return () => {
      isCancelled = true;
      if (renderTask) {
        renderTask.cancel();
      }
    };
  }, [pdfDoc, currentPage, scale, pageRotation, document]);

  // Handle zoom & view controls
  const handleZoomIn = () => setScale((s) => Math.min(s + 0.25, 3.0));
  const handleZoomOut = () => setScale((s) => Math.max(s - 0.25, 0.5));
  const handleFitWidth = () => {
    if (containerRef.current && pageSize.width > 0) {
      const containerWidth = containerRef.current.clientWidth - 48; // padding
      const newScale = containerWidth / pageSize.width;
      setScale(Math.max(0.5, Math.min(newScale, 2.5)));
    }
  };
  const handleRotate = () => setPageRotation((r) => (r + 90) % 360);

  // Keyboard navigation shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Don't intercept if focus is inside an input or select
      if (
        document &&
        e.target instanceof HTMLElement &&
        (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA")
      ) {
        return;
      }

      if (e.key === "ArrowLeft") {
        setCurrentPage((p) => Math.max(p - 1, 1));
      } else if (e.key === "ArrowRight") {
        setCurrentPage((p) => Math.min(p + 1, numPages));
      } else if (e.key === "+" || e.key === "=") {
        handleZoomIn();
      } else if (e.key === "-" || e.key === "_") {
        handleZoomOut();
      } else if (e.key === "0") {
        handleFitWidth();
      } else if (e.key === "r" || e.key === "R") {
        handleRotate();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [numPages, pageSize, document]);

  // Compute bounding box highlight overlays for the current page
  const pageEvidence = evidenceItems.filter((item) => {
    if (!document) return false;
    const docMatch =
      item.fileName === document.name ||
      document.name.toLowerCase().includes(item.documentType.toLowerCase());
    return docMatch && item.pageNumber !== null && item.pageNumber === currentPage;
  });

  return (
    <main className="evidence-viewer-panel" role="main" aria-label="Document and Evidence Viewer">
      {/* Viewer Navigation & Zoom Toolbar */}
      <div className="viewer-toolbar">
        <div className="toolbar-doc-title" style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <IconDocument size={14} className="text-muted" />
          <span className="doc-title-text" title={document?.name || "No document selected"}>
            {document?.name || "No document loaded"}
          </span>
          {document && (
            <span className="doc-badge-pill">{document.fileType.toUpperCase()}</span>
          )}
        </div>

        {/* Page Navigation */}
        <div className="toolbar-page-nav">
          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
            disabled={currentPage <= 1 || !document}
            title="Previous Page (Left Arrow)"
            aria-label="Previous Page"
          >
            <IconChevronLeft size={16} />
          </button>

          <span className="page-counter">
            Page <strong>{currentPage}</strong> of <strong>{numPages}</strong>
          </span>

          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={() => setCurrentPage((p) => Math.min(p + 1, numPages))}
            disabled={currentPage >= numPages || !document}
            title="Next Page (Right Arrow)"
            aria-label="Next Page"
          >
            <IconChevronRight size={16} />
          </button>
        </div>

        {/* Zoom & View Controls */}
        <div className="toolbar-zoom-controls">
          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={handleZoomOut}
            disabled={scale <= 0.5 || !document}
            title="Zoom Out (-)"
            aria-label="Zoom Out"
          >
            <IconZoomOut size={16} />
          </button>

          <span className="zoom-level-text">{Math.round(scale * 100)}%</span>

          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={handleZoomIn}
            disabled={scale >= 3.0 || !document}
            title="Zoom In (+)"
            aria-label="Zoom In"
          >
            <IconZoomIn size={16} />
          </button>

          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={handleFitWidth}
            disabled={!document}
            title="Fit to Width (0)"
            aria-label="Fit to Width"
          >
            <IconMaximize size={16} />
          </button>

          <button
            type="button"
            className="btn-toolbar-icon"
            onClick={handleRotate}
            disabled={!document}
            title="Rotate Page 90° (R)"
            aria-label="Rotate Page"
          >
            <IconRotate size={16} />
          </button>
        </div>
      </div>

      {/* Canvas / Render Area */}
      <div className="viewer-canvas-scroll" ref={containerRef} tabIndex={0} aria-label="Document view area">
        {isLoading && (
          <div className="viewer-state-msg">
            <div className="loading-spinner" />
            <p>Rendering document vector layers...</p>
          </div>
        )}

        {loadError && (
          <div className="viewer-state-msg error">
            <p>{loadError}</p>
          </div>
        )}

        {!document && !isLoading && (
          <div className="viewer-state-msg empty">
            <IconDocument size={36} className="text-muted" />
            <h3>No Document Selected</h3>
            <p>Select a document from the left navigation panel to inspect pages and compliance evidence.</p>
          </div>
        )}

        {document && !isLoading && !loadError && (
          <div
            className="canvas-stage-wrapper"
            style={{
              width: viewportDims.width > 0 ? `${viewportDims.width}px` : "auto",
              height: viewportDims.height > 0 ? `${viewportDims.height}px` : "auto"
            }}
          >
            {document.fileType === "pdf" ? (
              <canvas ref={canvasRef} className="pdf-canvas" />
            ) : (
              imageUrl && (
                <img
                  src={imageUrl}
                  alt={document.name}
                  className="raster-doc-img"
                  onLoad={(e) => {
                    const imgEl = e.currentTarget;
                    const natW = imgEl.naturalWidth || 595;
                    const natH = imgEl.naturalHeight || 842;
                    setPageSize({ width: natW, height: natH });
                    setViewportDims({ width: natW * scale, height: natH * scale });
                  }}
                  style={{
                    transform: `scale(${scale}) rotate(${pageRotation}deg)`,
                    transformOrigin: "top left"
                  }}
                />
              )
            )}

            {/* Bounding Box Overlays */}
            {viewportDims.width > 0 &&
              pageEvidence.map((ev) => {
                if (!ev.boundingBox) return null;

                const rect: ViewportRect | null = transformBBoxToViewport(
                  ev.boundingBox,
                  {
                    pageWidth: pageSize.width,
                    pageHeight: pageSize.height,
                    scale,
                    rotation: pageRotation
                  }
                );

                if (!rect) return null;

                const isSelected = ev.id === selectedEvidenceId;
                const isLiveActive = Boolean(activeLiveHighlightId && ev.id === activeLiveHighlightId);
                const isLiveDone = Boolean(
                  completedLiveHighlightIds && completedLiveHighlightIds.includes(ev.id)
                );
                const statusClass = ev.ruleStatus.toLowerCase();
                const isNearTop = rect.top < 24;

                return (
                  <div
                    key={ev.id}
                    className={`evidence-bbox-overlay ${statusClass} ${isSelected ? "selected" : ""} ${
                      isLiveActive ? "live-active" : isLiveDone ? "live-done" : ""
                    }`}
                    style={{
                      left: `${rect.left}px`,
                      top: `${rect.top}px`,
                      width: `${rect.width}px`,
                      height: `${rect.height}px`
                    }}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectEvidence(ev);
                      onSelectFinding(ev.ruleId);
                    }}
                    title={ev.rawSnippet ? `${ev.ruleId}: ${ev.rawSnippet}` : ev.ruleName}
                  >
                    <span
                      className={`bbox-label ${isNearTop ? "inside" : "above"}`}
                    >
                      {ev.ruleId} ({ev.ruleStatus})
                    </span>
                  </div>
                );
              })}
          </div>
        )}
      </div>
    </main>
  );
};
