import type { ValidationCapability } from "../../shared/types.ts";

export interface DocumentTypeCatalogueEntry {
  id: string;
  label: string;
  category:
    | "Identity"
    | "Income"
    | "Residence"
    | "Education"
    | "Banking"
    | "Civil records"
    | "Welfare/support"
    | "Other / Unclassified";
  description: string;
  validationCapability: ValidationCapability;
  capabilityNote: string;
  filenamePatterns: RegExp[];
}

export const DOCUMENT_TYPE_CATALOGUE: DocumentTypeCatalogueEntry[] = [
  {
    id: "AADHAAR",
    label: "Aadhaar Card",
    category: "Identity",
    description: "12-digit UIDAI identity card or e-Aadhaar PDF.",
    validationCapability: "full_rules",
    capabilityNote: "Format, Verhoeff checksum, OCR quality, and field extraction supported.",
    filenamePatterns: [/aadhaar/i, /uidai/i]
  },
  {
    id: "PAN_CARD",
    label: "PAN Card",
    category: "Identity",
    description: "Permanent Account Number card issued by Income Tax Department.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only; no PAN-specific rule pack.",
    filenamePatterns: [/pan/i]
  },
  {
    id: "VOTER_ID",
    label: "Voter ID (EPIC)",
    category: "Identity",
    description: "Electors Photo Identity Card.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only; no EPIC-specific rule pack.",
    filenamePatterns: [/voter/i, /epic/i]
  },
  {
    id: "INCOME_CERT",
    label: "Income Certificate",
    category: "Income",
    description: "Competent revenue authority certificate certifying annual family income.",
    validationCapability: "full_rules",
    capabilityNote: "Income parsing, INR normalization, issue-date validity, and OCR quality supported.",
    filenamePatterns: [/income/i, /inc_/i, /tahasildar/i, /tahsildar/i]
  },
  {
    id: "BANK_STATEMENT",
    label: "Financial / Income Proof",
    category: "Income",
    description: "Salary slip, Form 16, or bank statement used as financial proof.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only.",
    filenamePatterns: [/salary/i, /form16/i, /statement/i]
  },
  {
    id: "RESIDENCE_CERT",
    label: "Residence / Domicile Certificate",
    category: "Residence",
    description: "State/local authority certificate of permanent residence or nativity.",
    validationCapability: "full_rules",
    capabilityNote: "State/domicile extraction, date parsing, and OCR quality supported.",
    filenamePatterns: [/residence/i, /domicile/i, /nativity/i, /resi_/i]
  },
  {
    id: "MARKSHEET",
    label: "Academic Marksheet / Transcript",
    category: "Education",
    description: "Official board or university marksheet/grade report.",
    validationCapability: "full_rules",
    capabilityNote: "DOB extraction, percentage/marks parsing, and OCR quality supported.",
    filenamePatterns: [/mark/i, /transcript/i, /grade/i, /academic/i]
  },
  {
    id: "STUDENT_ID",
    label: "Student Identity / Bonafide",
    category: "Education",
    description: "Institutional student ID card or bonafide enrollment certificate.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only.",
    filenamePatterns: [/student/i, /bonafide/i, /college/i]
  },
  {
    id: "BANK_PASSBOOK",
    label: "Bank Passbook / Mandate",
    category: "Banking",
    description: "Front page of bank passbook showing account number and IFSC.",
    validationCapability: "full_rules",
    capabilityNote: "IFSC syntax, account extraction, and OCR quality supported.",
    filenamePatterns: [/bank/i, /passbook/i, /account/i, /ifsc/i]
  },
  {
    id: "BIRTH_CERT",
    label: "Birth Certificate",
    category: "Civil records",
    description: "Municipal or registrar-issued birth record.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only.",
    filenamePatterns: [/birth/i]
  },
  {
    id: "CASTE_CERT",
    label: "Caste / Category Certificate",
    category: "Welfare/support",
    description: "Statutory certificate verifying SC, ST, OBC, or SEBC category.",
    validationCapability: "full_rules",
    capabilityNote: "Category extraction, certificate number normalization, and OCR quality supported.",
    filenamePatterns: [/caste/i, /category/i, /community/i]
  },
  {
    id: "DISABILITY_CERT",
    label: "Disability Certificate (UDID)",
    category: "Welfare/support",
    description: "Unique Disability ID or medical board disability certificate.",
    validationCapability: "basic_ocr_only",
    capabilityNote: "Basic file integrity and OCR legibility checks only.",
    filenamePatterns: [/disability/i, /udid/i, /pwd/i]
  },
  {
    id: "APPLICATION_FORM",
    label: "Scheme Application Form",
    category: "Welfare/support",
    description: "Filled application form with applicant declarations.",
    validationCapability: "full_rules",
    capabilityNote: "Full field extraction and declaration checks supported.",
    filenamePatterns: [/appl/i, /form/i, /app_/i]
  },
  {
    id: "OTHER_UNCLASSIFIED",
    label: "Other / Unclassified Document",
    category: "Other / Unclassified",
    description: "Any other supporting document not listed above.",
    validationCapability: "unsupported",
    capabilityNote: "Unsupported for automated domain rules; file integrity and basic OCR legibility only.",
    filenamePatterns: []
  }
];

export interface DocumentGroupDefinition {
  id: string;
  name: string;
  description: string;
  suggestedDocTypes: string[];
}

export const DOCUMENT_GROUPS: DocumentGroupDefinition[] = [
  {
    id: "identity_address",
    name: "Identity and Address",
    description: "Compare name, date of birth, and address consistency across identity and residence proofs.",
    suggestedDocTypes: ["AADHAAR", "RESIDENCE_CERT", "PAN_CARD", "VOTER_ID"]
  },
  {
    id: "income_financial",
    name: "Income and Financial Proof",
    description: "Compare declared income, bank details, and supporting financial records.",
    suggestedDocTypes: ["INCOME_CERT", "BANK_PASSBOOK", "BANK_STATEMENT"]
  },
  {
    id: "student_scholarship",
    name: "Student and Scholarship Documents",
    description: "Check academic marksheets, income/caste/residence certificates, and application forms together.",
    suggestedDocTypes: ["APPLICATION_FORM", "MARKSHEET", "INCOME_CERT", "CASTE_CERT", "RESIDENCE_CERT", "BANK_PASSBOOK"]
  },
  {
    id: "employment_occupation",
    name: "Employment and Occupation",
    description: "Group identity, bank, and employment-related records for consistency review.",
    suggestedDocTypes: ["AADHAAR", "PAN_CARD", "BANK_PASSBOOK"]
  },
  {
    id: "pension_social",
    name: "Pension and Social Support",
    description: "Group age, identity, income, and bank passbook documents for social-support preparation.",
    suggestedDocTypes: ["AADHAAR", "BIRTH_CERT", "INCOME_CERT", "BANK_PASSBOOK"]
  },
  {
    id: "housing_residence",
    name: "Housing and Residence",
    description: "Group residence/domicile certificates with identity and income records.",
    suggestedDocTypes: ["RESIDENCE_CERT", "AADHAAR", "INCOME_CERT"]
  },
  {
    id: "disability_support",
    name: "Disability Support",
    description: "Group UDID/disability certificates with identity, income, and bank details.",
    suggestedDocTypes: ["DISABILITY_CERT", "AADHAAR", "INCOME_CERT", "BANK_PASSBOOK"]
  },
  {
    id: "custom_group",
    name: "Custom Document Group",
    description: "Check any user-selected collection of documents together without fixed slot requirements.",
    suggestedDocTypes: []
  }
];

export function getDocumentTypeById(docTypeId: string): DocumentTypeCatalogueEntry | null {
  return DOCUMENT_TYPE_CATALOGUE.find((d) => d.id === docTypeId) ?? null;
}

export function suggestDocumentTypeForFilename(fileName: string): DocumentTypeCatalogueEntry | null {
  for (const entry of DOCUMENT_TYPE_CATALOGUE) {
    if (entry.filenamePatterns.some((pat) => pat.test(fileName))) {
      return entry;
    }
  }
  return null;
}

export function getDocumentGroupById(groupId: string): DocumentGroupDefinition | null {
  return DOCUMENT_GROUPS.find((g) => g.id === groupId) ?? null;
}
