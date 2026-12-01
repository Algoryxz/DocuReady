import type {
  ApplicantSessionState,
  DocuReadyBridge,
  DocumentDescriptor
} from "../shared/types.ts";

export interface ReconcileRefreshResult {
  session: ApplicantSessionState;
  acceptedDocs: DocumentDescriptor[];
  desktopDocIdByBackendDocId: Record<string, string>;
}

/**
 * Start or refresh a workflow session while ensuring any desktop documents
 * selected before or during the async startup/upload are uploaded and retained.
 */
export async function reconcileRefreshSession(
  bridge: Pick<DocuReadyBridge, "getWorkflowSession" | "startApplication" | "addWorkflowDocuments">,
  options: {
    existingSession: ApplicantSessionState | null;
    schemeId: string;
    asOfDate: string;
    getCurrentDocuments: () => DocumentDescriptor[];
    isStale?: () => boolean;
  }
): Promise<ReconcileRefreshResult | null> {
  const { existingSession, schemeId, asOfDate, getCurrentDocuments, isStale } = options;

  let session = existingSession
    ? await bridge.getWorkflowSession(existingSession.app_id)
    : await bridge.startApplication(schemeId, asOfDate);

  if (isStale?.()) {
    return null;
  }

  if (existingSession) {
    return {
      session,
      acceptedDocs: getCurrentDocuments(),
      desktopDocIdByBackendDocId: {}
    };
  }

  const uploadedDocIds = new Set<string>();
  const acceptedDocIds = new Set<string>();
  const desktopDocIdByBackendDocId: Record<string, string> = {};

  while (true) {
    const currentDocs = getCurrentDocuments();
    const pendingDocs = currentDocs.filter((d) => !uploadedDocIds.has(d.id));
    if (pendingDocs.length === 0) {
      const acceptedDocs = currentDocs.filter((d) => acceptedDocIds.has(d.id));
      return {
        session,
        acceptedDocs,
        desktopDocIdByBackendDocId
      };
    }

    for (const d of pendingDocs) {
      uploadedDocIds.add(d.id);
    }

    const uploadRes = await bridge.addWorkflowDocuments(
      session.app_id,
      pendingDocs.map((d) => d.id)
    );
    if (isStale?.()) {
      return null;
    }

    if (uploadRes?.session) {
      session = uploadRes.session;
    }
    for (const id of uploadRes?.acceptedDocumentIds || []) {
      acceptedDocIds.add(id);
    }
    if (uploadRes?.desktopDocIdByBackendDocId) {
      Object.assign(desktopDocIdByBackendDocId, uploadRes.desktopDocIdByBackendDocId);
    } else if (session.documents) {
      const usedBackendIds = new Set<string>(Object.keys(desktopDocIdByBackendDocId));
      for (const doc of pendingDocs) {
        if (!acceptedDocIds.has(doc.id)) continue;
        const backendDoc = session.documents.find(
          (sd) =>
            sd.state === "ACTIVE" &&
            !usedBackendIds.has(sd.doc_id) &&
            sd.file_name === doc.name
        );
        if (backendDoc) {
          usedBackendIds.add(backendDoc.doc_id);
          desktopDocIdByBackendDocId[backendDoc.doc_id] = doc.id;
        }
      }
    }
  }
}
