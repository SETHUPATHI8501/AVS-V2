import React from 'react';
import { downloadCertificatePdf } from '../services/certificateExport';

export default function CertificateDownloadButton({ certificate, caseBundle }) {
  if (!certificate) return null;

  return (
    <div className="certificate-download">
      <button
        type="button"
        className="button button-ghost workflow-action-button"
        onClick={() => downloadCertificatePdf(certificate, caseBundle)}
      >
        Download PDF certificate
      </button>
      <span className="muted-text">
        PDF format only.
      </span>
    </div>
  );
}
