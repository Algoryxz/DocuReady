/**
 * Governed Welfare Scheme Catalogue and document slot requirements for DocuReady.
 * Aligns with docs/governance/SCHEME_SOURCE_AND_RULE_GOVERNANCE.md.
 */

import type { SchemeApprovalState } from "../../shared/types.ts";

export interface DocumentSlotRequirement {
  slot: string;
  label: string;
  description: string;
  mandatory: boolean;
  patterns: RegExp[];
}

export interface SchemeSourceRecord {
  rule_id: string;
  rule_version: string;
  scheme_id: string;
  issuing_authority: string;
  official_source_url: string;
  source_title: string;
  source_identifier: string;
  clause_page: string;
  published_at: string;
  effective_from: string;
  effective_to: string;
  retrieved_at: string;
  jurisdiction: "Central Government" | "Odisha Government" | "Other State Governments";
  sector:
    | "Scholarships and education assistance"
    | "Pension and social assistance"
    | "Health and medical assistance"
    | "Agriculture and farmer support"
    | "Housing and basic services"
    | "Disability support"
    | "Women, children and family welfare"
    | "Food security and ration-related schemes"
    | "Other officially documented welfare programmes";
  cohort: string;
  rule_text: string;
  interpretation: string;
  exceptions: string;
  reviewer: string;
  approval_state: SchemeApprovalState;
  next_recheck_at: string;
  conflicts: string;
}

export interface SchemeDefinition {
  id: string;
  name: string;
  authority: string;
  description: string;
  jurisdiction: SchemeSourceRecord["jurisdiction"];
  sector: SchemeSourceRecord["sector"];
  cohort: string;
  sourceRecord: SchemeSourceRecord;
  slots: DocumentSlotRequirement[];
}

export const SUPPORTED_SCHEMES: SchemeDefinition[] = [
  {
    id: "odisha_post_matric",
    name: "Odisha Post-Matric Scholarship",
    authority: "ST & SC Development, Minorities & Backward Classes Welfare Dept., Govt. of Odisha",
    description:
      "Post-matriculation scholarship preparation checklist for ST/SC/OBC/SEBC students in Odisha. Thresholds require verification against the active academic-year state notification.",
    jurisdiction: "Odisha Government",
    sector: "Scholarships and education assistance",
    cohort: "ST, SC, OBC, SEBC post-matric students domiciled in Odisha",
    sourceRecord: {
      rule_id: "SCH-OD-PMS-001",
      rule_version: "2026.11-baseline",
      scheme_id: "odisha_post_matric",
      issuing_authority: "ST & SC Development, Minorities & Backward Classes Welfare Dept., Govt. of Odisha",
      official_source_url: "https://scholarship.odisha.gov.in/",
      source_title: "State Scholarship Portal — Post-Matric Scholarship Guidelines",
      source_identifier: "Odisha State Scholarship Portal (historical baseline 2026-11-13)",
      clause_page: "Eligibility & Required Enclosures (portal guidelines)",
      published_at: "Not independently verified for 2026-27 cycle",
      effective_from: "2025-04-01",
      effective_to: "Pending annual circular verification",
      retrieved_at: "2026-11-13",
      jurisdiction: "Odisha Government",
      sector: "Scholarships and education assistance",
      cohort: "ST, SC, OBC, SEBC post-matric students domiciled in Odisha",
      rule_text: "Requires application form, income certificate, caste certificate, residence certificate, qualifying marksheet, and bank passbook.",
      interpretation: "Existing engine baseline checks ₹2,50,000 income ceiling; exact category-wise ceiling variations require annual circular check.",
      exceptions: "Category-specific income ceilings (e.g., ST/SC vs OBC/EBC) may vary by annual notification.",
      reviewer: "Smarak (Lane B Governance Review)",
      approval_state: "HUMAN_REVIEW_REQUIRED",
      next_recheck_at: "2026-12-15",
      conflicts: "Existing code ceiling (₹2,50,000) lacks full clause-level 2026-27 Gazette verification."
    },
    slots: [
      {
        slot: "APPLICATION_FORM",
        label: "Scheme Application Form",
        description: "Application form with applicant details and declarations.",
        mandatory: true,
        patterns: [/appl/i, /form/i, /app_/i]
      },
      {
        slot: "INCOME_CERT",
        label: "Income Certificate",
        description: "Competent revenue authority income certificate (verify active ceiling against current notification).",
        mandatory: true,
        patterns: [/income/i, /inc_/i, /tahasildar/i]
      },
      {
        slot: "CASTE_CERT",
        label: "Caste / Category Certificate",
        description: "Community certificate for ST, SC, OBC, or SEBC category.",
        mandatory: true,
        patterns: [/caste/i, /category/i, /community/i]
      },
      {
        slot: "RESIDENCE_CERT",
        label: "Residence / Domicile Certificate",
        description: "Proof of residence/domicile in Odisha.",
        mandatory: true,
        patterns: [/residence/i, /domicile/i, /nativity/i, /resi_/i]
      },
      {
        slot: "MARKSHEET",
        label: "Academic Marksheet",
        description: "Marksheet or grade report from qualifying examination.",
        mandatory: true,
        patterns: [/mark/i, /transcript/i, /grade/i, /academic/i]
      },
      {
        slot: "BANK_PASSBOOK",
        label: "Bank Passbook / Mandate",
        description: "Bank passbook showing account number and IFSC code.",
        mandatory: true,
        patterns: [/bank/i, /passbook/i, /account/i, /ifsc/i]
      }
    ]
  },
  {
    id: "general_scholarship",
    name: "General Merit-cum-Means Baseline",
    authority: "National Scholarship Portal (NSP) Baseline Reference",
    description: "Baseline multi-document preparation check for scholarship applications (advisory clerical baseline).",
    jurisdiction: "Central Government",
    sector: "Scholarships and education assistance",
    cohort: "Post-matric / merit-cum-means scholarship applicants",
    sourceRecord: {
      rule_id: "SCH-IN-NSP-BASE-001",
      rule_version: "2026.11-baseline",
      scheme_id: "general_scholarship",
      issuing_authority: "National Scholarship Portal (Ministry of Electronics & IT / Nodal Ministries)",
      official_source_url: "https://scholarships.gov.in/",
      source_title: "NSP General Document Preparation Baseline",
      source_identifier: "NSP Portal General Checklist",
      clause_page: "Applicant Document Checklist",
      published_at: "Not independently verified for current cycle",
      effective_from: "2025-04-01",
      effective_to: "Pending scheme-specific circular",
      retrieved_at: "2026-11-13",
      jurisdiction: "Central Government",
      sector: "Scholarships and education assistance",
      cohort: "General scholarship applicants",
      rule_text: "Baseline check across application form, income certificate, academic marksheet, and bank account proof.",
      interpretation: "Advisory preparation baseline only; specific central ministry schemes may require additional enclosures.",
      exceptions: "Scheme-specific guidelines supersede this baseline.",
      reviewer: "Smarak (Lane B Governance Review)",
      approval_state: "SECONDARY_SOURCE_ONLY",
      next_recheck_at: "2026-12-15",
      conflicts: "None recorded; advisory baseline only."
    },
    slots: [
      {
        slot: "APPLICATION_FORM",
        label: "Application Form",
        description: "Standard scheme application document.",
        mandatory: true,
        patterns: [/appl/i, /form/i]
      },
      {
        slot: "INCOME_CERT",
        label: "Income Certificate",
        description: "Financial means verification.",
        mandatory: true,
        patterns: [/income/i]
      },
      {
        slot: "MARKSHEET",
        label: "Academic Marksheet",
        description: "Merit qualification document.",
        mandatory: true,
        patterns: [/mark/i, /transcript/i]
      },
      {
        slot: "BANK_PASSBOOK",
        label: "Bank Account Proof",
        description: "Disbursement bank account details.",
        mandatory: true,
        patterns: [/bank/i, /passbook/i]
      }
    ]
  },
  {
    id: "pm_kisan_advisory",
    name: "PM-KISAN Samman Nidhi (Advisory Catalogue Entry)",
    authority: "Ministry of Agriculture & Farmers Welfare, Govt. of India",
    description: "Advisory catalogue entry. Official rule pack and land-record checks are pending source verification.",
    jurisdiction: "Central Government",
    sector: "Agriculture and farmer support",
    cohort: "Landholding farmer families",
    sourceRecord: {
      rule_id: "SCH-IN-PMKISAN-001",
      rule_version: "0.1-unverified",
      scheme_id: "pm_kisan_advisory",
      issuing_authority: "Ministry of Agriculture & Farmers Welfare, Govt. of India",
      official_source_url: "https://pmkisan.gov.in/",
      source_title: "PM-KISAN Operational Guidelines",
      source_identifier: "Pending Gazette/Circular Ingestion",
      clause_page: "Pending clause verification",
      published_at: "Pending",
      effective_from: "Pending",
      effective_to: "Pending",
      retrieved_at: "2026-11-29",
      jurisdiction: "Central Government",
      sector: "Agriculture and farmer support",
      cohort: "Landholding farmer families",
      rule_text: "Advisory catalogue placeholder; do not treat as verified eligibility criteria.",
      interpretation: "Runs only general identity/bank document legibility and cross-document checks.",
      exceptions: "Institutional and exclusion criteria not yet encoded.",
      reviewer: "Smarak (Lane B Governance Review)",
      approval_state: "UNVERIFIED",
      next_recheck_at: "2026-12-15",
      conflicts: "No verified rule pack; advisory only."
    },
    slots: [
      {
        slot: "AADHAAR",
        label: "Aadhaar Card",
        description: "Identity proof for e-KYC.",
        mandatory: false,
        patterns: [/aadhaar/i, /uidai/i]
      },
      {
        slot: "BANK_PASSBOOK",
        label: "Bank Passbook",
        description: "DBT-enabled bank account proof.",
        mandatory: false,
        patterns: [/bank/i, /passbook/i]
      }
    ]
  },
  {
    id: "odisha_madhu_babu_pension_advisory",
    name: "Madhu Babu Pension Yojana (Advisory Catalogue Entry)",
    authority: "Dept. of Social Security & Empowerment of Persons with Disabilities, Govt. of Odisha",
    description: "Advisory catalogue entry for Odisha social-assistance pension preparation. Official clause verification pending.",
    jurisdiction: "Odisha Government",
    sector: "Pension and social assistance",
    cohort: "Elderly, widow, and PwD residents of Odisha",
    sourceRecord: {
      rule_id: "SCH-OD-MBPY-001",
      rule_version: "0.1-unverified",
      scheme_id: "odisha_madhu_babu_pension_advisory",
      issuing_authority: "SSEPD Dept., Govt. of Odisha",
      official_source_url: "https://ssepd.odisha.gov.in/",
      source_title: "Madhu Babu Pension Yojana Guidelines",
      source_identifier: "Pending Gazette/Circular Ingestion",
      clause_page: "Pending clause verification",
      published_at: "Pending",
      effective_from: "Pending",
      effective_to: "Pending",
      retrieved_at: "2026-11-29",
      jurisdiction: "Odisha Government",
      sector: "Pension and social assistance",
      cohort: "Elderly, widow, and PwD residents of Odisha",
      rule_text: "Advisory catalogue placeholder; official age/income/residency rules pending verification.",
      interpretation: "Runs general document legibility and cross-document consistency only.",
      exceptions: "Category-specific relaxations not yet encoded.",
      reviewer: "Smarak (Lane B Governance Review)",
      approval_state: "UNVERIFIED",
      next_recheck_at: "2026-12-15",
      conflicts: "No verified rule pack; advisory only."
    },
    slots: [
      {
        slot: "AADHAAR",
        label: "Aadhaar Card",
        description: "Identity and age reference.",
        mandatory: false,
        patterns: [/aadhaar/i, /uidai/i]
      },
      {
        slot: "INCOME_CERT",
        label: "Income Certificate",
        description: "Annual income proof.",
        mandatory: false,
        patterns: [/income/i]
      },
      {
        slot: "RESIDENCE_CERT",
        label: "Residence Certificate",
        description: "Odisha domicile proof.",
        mandatory: false,
        patterns: [/residence/i, /domicile/i]
      },
      {
        slot: "BANK_PASSBOOK",
        label: "Bank Passbook",
        description: "Bank account details.",
        mandatory: false,
        patterns: [/bank/i, /passbook/i]
      }
    ]
  }
];

export function getSchemeById(schemeId: string): SchemeDefinition | null {
  if (!schemeId || typeof schemeId !== "string") {
    return null;
  }
  return SUPPORTED_SCHEMES.find((s) => s.id === schemeId) ?? null;
}

export function isSchemeVerifiedForBindingChecks(scheme: SchemeDefinition): boolean {
  return scheme.sourceRecord.approval_state === "OFFICIAL_SOURCE_VERIFIED";
}

export function matchDocumentToSlot(
  fileName: string,
  scheme: SchemeDefinition
): DocumentSlotRequirement | null {
  for (const slotReq of scheme.slots) {
    for (const pattern of slotReq.patterns) {
      if (pattern.test(fileName)) {
        return slotReq;
      }
    }
  }
  return null;
}
