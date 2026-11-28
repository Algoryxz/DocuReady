import React, { useMemo, useState } from "react";
import type { DocumentDescriptor, RedactedAuditResult } from "../../shared/types.ts";
import { matchDocumentToSlot, type SchemeDefinition } from "../utils/schemeRequirements.ts";
import { IconDocument, IconSearch, IconReplace, IconTrash, IconEye } from "./Icons.tsx";

export interface DocumentLibraryProps {
  documents: DocumentDescriptor[];
  scheme: SchemeDefinition;
  packetId: string | null;
  asOfDate: string;
  auditResult: RedactedAuditResult | null;
  findingCountsByDocument: Record<string, { pass: number; fail: number; warn: number }>;
  onSelectDocument: (doc: DocumentDescriptor) => void;
  onReplaceDocument: (doc: DocumentDescriptor) => void;
  onRemoveDocument: (doc: DocumentDescriptor) => void;
  onAddDocuments: () => void;
  isAuditing: boolean;
}

export const DocumentLibrary: React.FC<DocumentLibraryProps> = ({
  documents,
  scheme,
  packetId,
  asOfDate,
  auditResult,
  findingCountsByDocument,
  onSelectDocument,
  onReplaceDocument,
  onRemoveDocument,
  onAddDocuments,
  isAuditing
}) => {
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<string>("ALL");

  const filteredDocs = useMemo(() => {
    return documents.filter((doc) => {
      const slot = matchDocumentToSlot(doc.name, scheme);
      const matchesType =
        typeFilter === "ALL" ||
        (typeFilter === "PDF" && doc.fileType === "pdf") ||
        (typeFilter === "IMAGE" && doc.fileType !== "pdf") ||
        (slot && slot.slot === typeFilter);
      const q = searchQuery.trim().toLowerCase();
      const matchesSearch =
        !q ||
        doc.name.toLowerCase().includes(q) ||
        (slot?.label.toLowerCase().includes(q) ?? false);
      return matchesType && matchesSearch;
    });
  }, [documents, scheme, typeFilter, searchQuery]);

  return (
    <section className="archive-panel" aria-label="Document Library">
      <div className="archive-panel-header">
        <div>
          <span className="archive-kicker">Archival Register</span>
          <h2 className="archive-page-title">Document Library</h2>
          <p className="archive-subtitle">
            Structured index of all staged applicant records, assigned scheme categories, and verification counts.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          onClick={onAddDocuments}
          disabled={isAuditing}
        >
          + Add Records
        </button>
      </div>

      {/* Scrollable Rectangular Filters */}
      <div className="archive-filter-bar" role="region" aria-label="Library filters">
        <div className="archive-search-box">
          <IconSearch size={14} className="search-icon" />
          <input
            type="text"
            className="archive-input"
            placeholder="Search by file name or category..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            aria-label="Search document library"
          />
        </div>
        <div className="scrollable-filter-strip" role="tablist" aria-label="Filter by document category">
          {["ALL", "PDF", "IMAGE", ...scheme.slots.map((s) => s.slot)].map((f) => (
            <button
              key={f}
              type="button"
              role="tab"
              aria-selected={typeFilter === f}
              className={`filter-rect ${typeFilter === f ? "active" : ""}`}
              onClick={() => setTypeFilter(f)}
            >
              {f === "ALL" ? `All (${documents.length})` : f.replace(/_/g, " ")}
            </button>
          ))}
        </div>
        {(searchQuery || typeFilter !== "ALL") && (
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={() => {
              setSearchQuery("");
              setTypeFilter("ALL");
            }}
          >
            Reset
          </button>
        )}
      </div>

      {documents.length === 0 ? (
        <div className="archive-empty-card">
          <IconDocument size={28} className="text-muted" />
          <h3>No Records in Current Session</h3>
          <p>Add applicant PDF or image documents to build the archival register for this verification packet.</p>
          <button type="button" className="btn btn-primary" onClick={onAddDocuments}>
            Browse Files
          </button>
        </div>
      ) : (
        <div className="archive-table-wrap">
          <table className="archive-table">
            <thead>
              <tr>
                <th>Record Name</th>
                <th>Assigned Category</th>
                <th>Packet / Date</th>
                <th>Format &amp; Size</th>
                <th>Verification Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredDocs.map((doc) => {
                const slot = matchDocumentToSlot(doc.name, scheme);
                const counts = findingCountsByDocument[doc.name] || { pass: 0, fail: 0, warn: 0 };
                const totalFindings = counts.pass + counts.fail + counts.warn;

                return (
                  <tr key={doc.id}>
                    <td>
                      <button
                        type="button"
                        className="library-doc-link"
                        onClick={() => onSelectDocument(doc)}
                      >
                        <IconDocument size={14} />
                        <span>{doc.name}</span>
                      </button>
                    </td>
                    <td>
                      <span className="archive-category-tag">
                        {slot ? slot.label : "Unassigned / Supporting"}
                      </span>
                    </td>
                    <td className="mono-cell">
                      <div>{packetId || "Session Staging"}</div>
                      <div className="text-muted">{asOfDate}</div>
                    </td>
                    <td className="mono-cell">
                      {doc.fileType.toUpperCase()} &middot; {(doc.size / 1024).toFixed(1)} KB
                    </td>
                    <td>
                      {!auditResult ? (
                        <span className="status-tag-rect neutral">Staged · Awaiting audit</span>
                      ) : counts.fail > 0 ? (
                        <span className="status-tag-rect fail">{counts.fail} Defect(s)</span>
                      ) : counts.warn > 0 ? (
                        <span className="status-tag-rect warn">{counts.warn} Review / Warn</span>
                      ) : totalFindings > 0 ? (
                        <span className="status-tag-rect pass">{counts.pass} Passed</span>
                      ) : (
                        <span className="status-tag-rect neutral">Evaluated</span>
                      )}
                    </td>
                    <td>
                      <div className="library-actions">
                        <button
                          type="button"
                          className="btn btn-outline btn-xs"
                          onClick={() => onSelectDocument(doc)}
                          title="Inspect document"
                        >
                          <IconEye size={12} /> Inspect
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-xs"
                          onClick={() => onReplaceDocument(doc)}
                          disabled={isAuditing}
                          title="Replace document"
                        >
                          <IconReplace size={12} />
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-xs"
                          onClick={() => onRemoveDocument(doc)}
                          disabled={isAuditing}
                          title="Remove document"
                        >
                          <IconTrash size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
