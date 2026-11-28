/**
 * Scheme definitions and document slot requirements for DocuReady
 */

export interface DocumentSlotRequirement {
  slot: string;
  label: string;
  description: string;
  mandatory: boolean;
  patterns: RegExp[];
}

export interface SchemeDefinition {
  id: string;
  name: string;
  authority: string;
  description: string;
  slots: DocumentSlotRequirement[];
}

export const SUPPORTED_SCHEMES: SchemeDefinition[] = [
  {
    id: "odisha_post_matric",
    name: "Odisha Post-Matric Scholarship",
    authority: "ST & SC Development, Minorities & Backward Classes Welfare Dept.",
    description: "Financial assistance for post-matriculation studies for ST, SC, OBC, and SEBC students in Odisha.",
    slots: [
      {
        slot: "APPLICATION_FORM",
        label: "Scheme Application Form",
        description: "Official multi-page application form with applicant details and signatures.",
        mandatory: true,
        patterns: [/appl/i, /form/i, /app_/i]
      },
      {
        slot: "INCOME_CERT",
        label: "Income Certificate",
        description: "Competent revenue authority certificate certifying annual family income <= Rs 2,50,000.",
        mandatory: true,
        patterns: [/income/i, /inc_/i, /tahasildar/i]
      },
      {
        slot: "CASTE_CERT",
        label: "Caste / Category Certificate",
        description: "Statutory community certificate verifying ST, SC, OBC, or SEBC eligibility.",
        mandatory: true,
        patterns: [/caste/i, /category/i, /community/i]
      },
      {
        slot: "RESIDENCE_CERT",
        label: "Residence / Domicile Certificate",
        description: "Proof of permanent residence within the State of Odisha.",
        mandatory: true,
        patterns: [/residence/i, /domicile/i, /nativity/i, /resi_/i]
      },
      {
        slot: "MARKSHEET",
        label: "Academic Marksheet",
        description: "Official marksheet or grade report from the qualifying board or university.",
        mandatory: true,
        patterns: [/mark/i, /transcript/i, /grade/i, /academic/i]
      },
      {
        slot: "BANK_PASSBOOK",
        label: "Bank Passbook / Mandate",
        description: "Front page of bank passbook or mandate showing applicant account number and IFSC code.",
        mandatory: true,
        patterns: [/bank/i, /passbook/i, /account/i, /ifsc/i]
      }
    ]
  },
  {
    id: "general_scholarship",
    name: "General Merit-cum-Means Baseline",
    authority: "National Scholarship Portal (NSP) Standard Guidelines",
    description: "Baseline multi-document compliance evaluation under standard clerical guidelines.",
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
  }
];

export function getSchemeById(schemeId: string): SchemeDefinition {
  return (
    SUPPORTED_SCHEMES.find((s) => s.id === schemeId) ||
    SUPPORTED_SCHEMES[0]
  );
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
