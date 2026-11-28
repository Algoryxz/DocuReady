import type { NormalizedEvidenceItem, RedactedFinding } from "../../shared/types.ts";

export type FindingClassification =
  | "Confirmed discrepancy"
  | "Possible difference"
  | "Missing information"
  | "Unable to read or verify"
  | "Needs human review"
  | "Looks okay";

export interface PlainFindingContent {
  title: string;
  classification: FindingClassification;
  group: "attention" | "missing" | "possible" | "okay";
  whatWeNoticed: string;
  whereFound: string;
  whyItMatters: string;
  whatYouCanDo: string[];
  whatHappensNext: string;
}

export function classifyFinding(finding: RedactedFinding): FindingClassification {
  const status = finding.status.toUpperCase();
  const reason = (finding.reason_code || "").toUpperCase();

  if (status === "PASS") return "Looks okay";
  if (status === "MISSING") return "Missing information";
  if (status === "FAIL") return "Confirmed discrepancy";
  if (
    reason.includes("POOR_SCAN") ||
    reason.includes("UNREADABLE") ||
    reason.includes("CONFIDENCE") ||
    reason.includes("OCR")
  ) {
    return "Unable to read or verify";
  }
  if (status === "REVIEW" || status === "MANUAL_REVIEW") {
    return "Needs human review";
  }
  return "Possible difference";
}

export function toPlainFinding(
  finding: RedactedFinding,
  evidenceItems: NormalizedEvidenceItem[]
): PlainFindingContent {
  const classification = classifyFinding(finding);
  const group: PlainFindingContent["group"] =
    classification === "Confirmed discrepancy"
      ? "attention"
      : classification === "Missing information"
      ? "missing"
      : classification === "Looks okay"
      ? "okay"
      : "possible";

  const ruleId = finding.rule_id.toUpperCase();
  const docs = finding.documents_involved || [];
  const docListText = docs.length > 0 ? docs.join(", ") : "the uploaded documents";

  const locatedPages = evidenceItems
    .filter((ev) => ev.ruleId === finding.rule_id && ev.fileName)
    .map((ev) =>
      ev.pageNumber !== null && ev.pageNumber > 0
        ? `${ev.fileName} (Page ${ev.pageNumber})`
        : `${ev.fileName} (Page unavailable)`
    );
  const whereFound =
    locatedPages.length > 0
      ? Array.from(new Set(locatedPages)).join(" · ")
      : docs.length > 0
      ? `${docListText} (Page unavailable)`
      : "Page unavailable";

  // Plain-English title & practical explanation derived from real rule_id / message
  let title = finding.rule_name;
  let whatWeNoticed = finding.message || finding.rule_name;
  let whyItMatters =
    "Checking this detail before you submit helps prevent delays or follow-up queries during official review.";
  let whatYouCanDo: string[] = [];

  if (ruleId.includes("NAME") && classification !== "Looks okay") {
    title = "The name on these documents is written differently";
    whyItMatters =
      "Even small spelling differences or abbreviations between certificates can slow down verification or raise questions about whether all records belong to the same applicant.";
    whatYouCanDo = [
      "Check whether both documents belong to the same applicant.",
      "Confirm which spelling matches your official application.",
      "Upload an updated document if one of them contains an error."
    ];
  } else if (ruleId.includes("DOB") && classification !== "Looks okay") {
    title = "The date of birth does not match across documents";
    whyItMatters =
      "Applications usually require the same date of birth on your application form, identity record, and academic marksheet.";
    whatYouCanDo = [
      "Compare the date of birth printed on each document.",
      "Replace any document that shows an incorrect date."
    ];
  } else if (ruleId.includes("INCOME") || ruleId.includes("CEIL")) {
    if (classification === "Looks okay") {
      title = "Income details look consistent with the scheme limit";
      whyItMatters = "Your income certificate meets the expected limit for this check.";
    } else {
      title = "Income certificate details need attention";
      whyItMatters =
        "Income thresholds and certificate issue dates are key requirements for this scheme.";
      whatYouCanDo = [
        "Check the annual family income figure and issue date on your certificate.",
        "Upload a newer or corrected income certificate if needed."
      ];
    }
  } else if (classification === "Missing information") {
    title = `A required document is missing (${docListText})`;
    whyItMatters =
      "Applications without all required documents are typically marked incomplete by the reviewing office.";
    whatYouCanDo = [
      "Locate the missing document on your computer.",
      "Upload it here and run the check again."
    ];
  } else if (classification === "Unable to read or verify") {
    title = "Part of a document was hard to read clearly";
    whyItMatters =
      "Blurry scans, low contrast, or angled pages can prevent automated reading from being certain. This is not a rejection—it simply needs a pair of eyes.";
    whatYouCanDo = [
      "Open the document preview to inspect the text yourself.",
      "If the scan is blurry, upload a clearer copy and check again."
    ];
  } else if (classification === "Needs human review") {
    title = `${finding.rule_name} needs a quick human check`;
    whyItMatters =
      "DocuReady paused here rather than guessing, so you or a reviewer can confirm the exact detail on the page.";
    whatYouCanDo = [
      "View the highlighted section in the document.",
      "Confirm that the detail is accurate before you submit."
    ];
  } else if (classification === "Looks okay") {
    whyItMatters = "No discrepancy was found in the supplied documents for this check.";
  }

  if (whatYouCanDo.length === 0 && finding.remediation) {
    whatYouCanDo = [finding.remediation];
  } else if (
    whatYouCanDo.length > 0 &&
    finding.remediation &&
    !finding.remediation.toLowerCase().includes("no action required")
  ) {
    whatYouCanDo = [...whatYouCanDo, finding.remediation];
  }

  const whatHappensNext =
    classification === "Looks okay"
      ? "No action is needed for this item."
      : classification === "Needs human review" || classification === "Unable to read or verify"
      ? "Requires your visual confirmation before submitting."
      : "Still needs attention — replace the document or verify before official submission.";

  return {
    title,
    classification,
    group,
    whatWeNoticed,
    whereFound,
    whyItMatters,
    whatYouCanDo,
    whatHappensNext
  };
}
