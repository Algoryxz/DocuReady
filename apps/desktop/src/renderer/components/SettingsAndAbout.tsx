import React from "react";
import { DocuReadyArchivalLogo, IconShield, IconSun, IconMoon } from "./Icons.tsx";

export type ThemePreference = "light" | "dark" | "system";

export interface SettingsDropdownProps {
  isOpen: boolean;
  themePreference: ThemePreference;
  reducedMotion: boolean;
  sidebarCollapsed: boolean;
  onChangeTheme: (theme: ThemePreference) => void;
  onToggleReducedMotion: () => void;
  onToggleSidebar: () => void;
  onOpenAbout: () => void;
  onClose: () => void;
}

export const SettingsDropdown: React.FC<SettingsDropdownProps> = ({
  isOpen,
  themePreference,
  reducedMotion,
  sidebarCollapsed,
  onChangeTheme,
  onToggleReducedMotion,
  onToggleSidebar,
  onOpenAbout,
  onClose
}) => {
  if (!isOpen) return null;

  return (
    <div className="settings-dropdown" role="dialog" aria-label="Application Settings">
      <div className="settings-group">
        <div className="settings-label">Appearance &amp; Theme</div>
        <div className="settings-theme-row">
          <button
            type="button"
            className={`theme-opt-btn ${themePreference === "light" ? "active" : ""}`}
            onClick={() => onChangeTheme("light")}
          >
            <IconSun size={13} /> Reading Room
          </button>
          <button
            type="button"
            className={`theme-opt-btn ${themePreference === "dark" ? "active" : ""}`}
            onClick={() => onChangeTheme("dark")}
          >
            <IconMoon size={13} /> After Hours
          </button>
          <button
            type="button"
            className={`theme-opt-btn ${themePreference === "system" ? "active" : ""}`}
            onClick={() => onChangeTheme("system")}
          >
            System
          </button>
        </div>
      </div>

      <div className="settings-group">
        <div className="settings-label">Accessibility &amp; Workspace</div>
        <label className="settings-toggle-row">
          <span>Reduce motion &amp; transitions</span>
          <input
            type="checkbox"
            checked={reducedMotion}
            onChange={onToggleReducedMotion}
          />
        </label>
        <label className="settings-toggle-row">
          <span>Compact left navigation rail</span>
          <input
            type="checkbox"
            checked={sidebarCollapsed}
            onChange={onToggleSidebar}
          />
        </label>
      </div>

      <div className="settings-group">
        <div className="settings-label">Privacy Architecture</div>
        <div className="settings-privacy-box">
          <IconShield size={13} />
          <span>Local Processing &middot; Ephemeral Workspace. Uploaded files stay in local session storage.</span>
        </div>
      </div>

      <div className="settings-footer">
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => {
            onClose();
            onOpenAbout();
          }}
        >
          About DocuReady
        </button>
        <button type="button" className="btn btn-primary btn-sm" onClick={onClose}>
          Done
        </button>
      </div>
    </div>
  );
};

export interface AboutModalProps {
  isOpen: boolean;
  appVersion: string;
  onClose: () => void;
}

export const AboutModal: React.FC<AboutModalProps> = ({ isOpen, appVersion, onClose }) => {
  if (!isOpen) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-content" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="About DocuReady">
        <div className="modal-header">
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <DocuReadyArchivalLogo size={28} />
            <div>
              <h3 style={{ margin: 0 }}>DocuReady Desktop</h3>
              <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                Version {appVersion} &middot; The Modern Archive
              </span>
            </div>
          </div>
          <button type="button" className="btn-close" onClick={onClose} aria-label="Close About">
            ✕
          </button>
        </div>

        <div className="modal-body about-body">
          <section className="about-section">
            <h4>What DocuReady Is</h4>
            <p>
              DocuReady is a local-processing document-readiness preparation aid for students, applicants, and clerical reviewers. It organises applicant packets, extracts text with page and bounding-box provenance, compares details across records, and highlights discrepancies before official portal submission.
            </p>
          </section>

          <section className="about-section">
            <h4>Team &amp; Project Attribution</h4>
            <p>
              Built by <strong>Team Algoryxz</strong> (Smarak Padhi, Deeptiman, Akriti, and Susmita) for <strong>NIRMAN 6.0</strong>.
            </p>
          </section>

          <section className="about-section">
            <h4>Important Limitations</h4>
            <p>
              DocuReady is an advisory preparation tool. It is not a government portal, legal authority, or identity verification service, and a passing readiness score does not guarantee statutory approval.
            </p>
          </section>

          <section className="about-section">
            <h4>Acknowledgements &amp; Licences</h4>
            <p className="mono-cell">
              Apache-2.0 License &middot; Electron &middot; React &middot; PDF.js &middot; PyMuPDF &middot; Tesseract OCR 5.4.0
            </p>
          </section>
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn-primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
