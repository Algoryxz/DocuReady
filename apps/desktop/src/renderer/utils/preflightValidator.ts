import type { DocumentDescriptor } from "../../shared/types.ts";
import {
  type DocumentSlotRequirement,
  type SchemeDefinition,
  matchDocumentToSlot
} from "./schemeRequirements.ts";

export interface PreflightIssue {
  id: string;
  type: "error" | "warning" | "info";
  title: string;
  message: string;
  remediation?: string;
  documentId?: string;
  slot?: string;
}

export interface PreflightReport {
  isReadyForAudit: boolean;
  totalSize: number;
  documentCount: number;
  matchedSlots: Array<{
    slot: DocumentSlotRequirement;
    document: DocumentDescriptor;
  }>;
  missingMandatorySlots: DocumentSlotRequirement[];
  unmatchedDocuments: DocumentDescriptor[];
  issues: PreflightIssue[];
}

const MAX_FILE_SIZE = 50 * 1024 * 1024; // 50MB
const MAX_PACKET_SIZE = 200 * 1024 * 1024; // 200MB
const ALLOWED_EXTS = new Set(["pdf", "png", "jpg", "jpeg"]);

export function runClientPreflight(
  documents: DocumentDescriptor[],
  scheme: SchemeDefinition
): PreflightReport {
  const issues: PreflightIssue[] = [];
  let totalSize = 0;

  const seenNames = new Map<string, string>(); // name -> docId
  const seenSizes = new Map<number, string>(); // size -> docId

  for (const doc of documents) {
    totalSize += doc.size;

    // 1. File size checks
    if (doc.size === 0) {
      issues.push({
        id: `empty-${doc.id}`,
        type: "error",
        title: "Empty Document File",
        message: `'${doc.name}' is 0 bytes and cannot be parsed.`,
        remediation: "Replace with a valid, non-empty scanned file.",
        documentId: doc.id
      });
    } else if (doc.size > MAX_FILE_SIZE) {
      issues.push({
        id: `oversize-${doc.id}`,
        type: "error",
        title: "File Exceeds Size Limit",
        message: `'${doc.name}' exceeds the 50MB maximum upload limit.`,
        remediation: "Compress or re-scan the document at 200-300 DPI.",
        documentId: doc.id
      });
    }

    // 2. Format checks
    const ext = doc.name.split(".").pop()?.toLowerCase() || "";
    if (!ALLOWED_EXTS.has(ext) && doc.fileType !== "pdf" && doc.fileType !== "png" && doc.fileType !== "jpeg") {
      issues.push({
        id: `format-${doc.id}`,
        type: "error",
        title: "Unsupported File Format",
        message: `'${doc.name}' has format '.${ext}'. Only PDF and raster scans (PNG, JPG) are supported.`,
        remediation: "Convert file to PDF or standard PNG/JPEG.",
        documentId: doc.id
      });
    }

    // 3. Duplicate checks
    if (seenNames.has(doc.name)) {
      issues.push({
        id: `dup-name-${doc.id}`,
        type: "warning",
        title: "Duplicate Filename",
        message: `Multiple files uploaded with the name '${doc.name}'.`,
        remediation: "Ensure distinct documents have descriptive names.",
        documentId: doc.id
      });
    } else {
      seenNames.set(doc.name, doc.id);
    }

    if (seenSizes.has(doc.size) && doc.size > 1024) {
      issues.push({
        id: `dup-size-${doc.id}`,
        type: "info",
        title: "Identical File Size Detected",
        message: `'${doc.name}' shares exact byte length with another file in this session.`,
        remediation: "Verify that duplicate uploads were not staged accidentally.",
        documentId: doc.id
      });
    } else {
      seenSizes.set(doc.size, doc.id);
    }
  }

  // 4. Packet size check
  if (totalSize > MAX_PACKET_SIZE) {
    issues.push({
      id: "oversize-packet",
      type: "error",
      title: "Packet Exceeds Total Limit",
      message: `Total staged packet size (${(totalSize / 1024 / 1024).toFixed(1)} MB) exceeds the 200MB limit.`,
      remediation: "Remove extraneous files before running audit."
    });
  }

  // 5. Scheme slot matching
  const matchedSlots: Array<{
    slot: DocumentSlotRequirement;
    document: DocumentDescriptor;
  }> = [];
  const matchedSlotIds = new Set<string>();
  const unmatchedDocuments: DocumentDescriptor[] = [];

  for (const doc of documents) {
    const matchedSlot = matchDocumentToSlot(doc.name, scheme);
    if (matchedSlot && !matchedSlotIds.has(matchedSlot.slot)) {
      matchedSlots.push({ slot: matchedSlot, document: doc });
      matchedSlotIds.add(matchedSlot.slot);
    } else {
      unmatchedDocuments.push(doc);
    }
  }

  const missingMandatorySlots = scheme.slots.filter(
    (s) => s.mandatory && !matchedSlotIds.has(s.slot)
  );

  if (missingMandatorySlots.length > 0 && documents.length > 0) {
    for (const missing of missingMandatorySlots) {
      issues.push({
        id: `missing-slot-${missing.slot}`,
        type: "warning",
        title: `Missing Slot: ${missing.label}`,
        message: `Scheme requires '${missing.label}', but no matching document was identified.`,
        remediation: `Upload ${missing.label} to prevent incomplete evaluation.`,
        slot: missing.slot
      });
    }
  }

  const hasFatalErrors = issues.some((i) => i.type === "error");
  const isReadyForAudit = documents.length > 0 && !hasFatalErrors;

  return {
    isReadyForAudit,
    totalSize,
    documentCount: documents.length,
    matchedSlots,
    missingMandatorySlots,
    unmatchedDocuments,
    issues
  };
}
