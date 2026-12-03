const PAGE_MARGIN = 18;
const FOOTER_SPACE = 20;
const ROW_LINE_HEIGHT = 4.8;
const COLORS = {
  navy: [20, 45, 64],
  cyan: [62, 190, 205],
  ink: [32, 45, 59],
  muted: [86, 103, 119],
  line: [205, 217, 226],
  pale: [247, 250, 252],
  section: [232, 241, 247],
  warning: [255, 239, 211],
  warningInk: [101, 62, 16],
};

function pdfText(value) {
  return String(value ?? 'Not recorded')
    .replace(/[–—]/g, '-')
    .replace(/≥/g, '>=')
    .replace(/·/g, '|')
    .replace(/→/g, '->')
    .replace(/[^\x20-\x7E]/g, ' ')
    .trim() || 'Not recorded';
}

function latest(items) {
  return Array.isArray(items) && items.length ? items[0] : null;
}

function safeFileName(value) {
  return String(value || 'ASVRF-certificate').replace(/[^a-zA-Z0-9_-]/g, '_');
}

export async function downloadCertificatePdf(certificate, caseBundle) {
  const { jsPDF } = await import('jspdf');
  const document = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageWidth = document.internal.pageSize.getWidth();
  const pageHeight = document.internal.pageSize.getHeight();
  const contentWidth = pageWidth - PAGE_MARGIN * 2;
  const job = latest(caseBundle?.sanitization_jobs);
  const verification = latest(caseBundle?.verifications);
  const evidence = latest(caseBundle?.evidence_items);
  const risk = caseBundle?.risk_assessment;
  const manifestOnly = Boolean(
    evidence && (
      evidence.tool_name === 'asvrf-simulated-manifest' ||
      String(evidence.source_path || '').startsWith('evidence://')
    )
  );
  const simulatedExecution = Boolean(
    job && ['simulated_adapter', 'dry_run', 'controlled_test_file'].includes(job.execution_mode)
  );
  const recordBadge = simulatedExecution || manifestOnly ? 'SIMULATION RECORD' : 'CASE RECORD';
  const certificateId = pdfText(certificate.certificate_id);
  const labelWidth = 45;
  let y = 0;

  function drawFirstPageHeader() {
    document.setFillColor(...COLORS.navy);
    document.rect(0, 0, pageWidth, 43, 'F');
    document.setFillColor(...COLORS.cyan);
    document.rect(0, 0, 3, 43, 'F');

    document.setTextColor(255, 255, 255);
    document.setFont('helvetica', 'bold');
    document.setFontSize(8.5);
    document.text('ASVRF  |  DIGITAL FORENSICS', PAGE_MARGIN, 11);
    document.setFontSize(19);
    document.text('FORENSIC CASE REPORT', PAGE_MARGIN, 23);
    document.setFont('helvetica', 'normal');
    document.setFontSize(9.5);
    document.text('Certificate and operational case record', PAGE_MARGIN, 32);
    document.setFontSize(8);
    document.text('Not a third-party or department-issued certification', PAGE_MARGIN, 38);

    document.setFillColor(...COLORS.warning);
    document.roundedRect(pageWidth - 68, 9, 50, 9, 2, 2, 'F');
    document.setTextColor(...COLORS.warningInk);
    document.setFont('helvetica', 'bold');
    document.setFontSize(7.5);
    document.text(recordBadge, pageWidth - 64, 15);
    y = 51;
  }

  function drawRunningHeader() {
    document.setFillColor(...COLORS.navy);
    document.rect(0, 0, pageWidth, 18, 'F');
    document.setTextColor(255, 255, 255);
    document.setFont('helvetica', 'bold');
    document.setFontSize(8.5);
    document.text('ASVRF  |  FORENSIC CASE REPORT', PAGE_MARGIN, 11);
    document.setFont('helvetica', 'normal');
    document.setFontSize(8);
    document.text(certificateId, pageWidth - PAGE_MARGIN, 11, { align: 'right' });
    y = 27;
  }

  function addPage() {
    document.addPage();
    drawRunningHeader();
  }

  function ensureSpace(height) {
    if (y + height > pageHeight - PAGE_MARGIN - FOOTER_SPACE) addPage();
  }

  function drawSectionHeading(title) {
    document.setFillColor(...COLORS.section);
    document.roundedRect(PAGE_MARGIN, y, contentWidth, 9, 1.5, 1.5, 'F');
    document.setFillColor(...COLORS.cyan);
    document.rect(PAGE_MARGIN, y, 1.5, 9, 'F');
    document.setFont('helvetica', 'bold');
    document.setFontSize(10.5);
    document.setTextColor(...COLORS.navy);
    document.text(pdfText(title), PAGE_MARGIN + 5, y + 6);
    y += 13;
  }

  function addMetadata(fields) {
    const gap = 5;
    const cellWidth = (contentWidth - gap) / 2;
    const padding = 4;

    for (let index = 0; index < fields.length; index += 2) {
      const pair = fields.slice(index, index + 2);
      document.setFont('helvetica', 'normal');
      document.setFontSize(9.5);
      const values = pair.map(([, value]) => document.splitTextToSize(
        pdfText(value),
        cellWidth - padding * 2
      ));
      const cellHeight = Math.max(19, ...values.map((lines) => 11 + lines.length * 4.2));
      ensureSpace(cellHeight + gap);

      pair.forEach(([label], column) => {
        const x = PAGE_MARGIN + column * (cellWidth + gap);
        document.setDrawColor(...COLORS.line);
        document.setFillColor(...COLORS.pale);
        document.roundedRect(x, y, cellWidth, cellHeight, 1.5, 1.5, 'FD');
        document.setFont('helvetica', 'bold');
        document.setFontSize(8);
        document.setTextColor(...COLORS.muted);
        document.text(pdfText(label).toUpperCase(), x + padding, y + 5.5);
        document.setFont('helvetica', 'normal');
        document.setFontSize(9.5);
        document.setTextColor(...COLORS.ink);
        document.text(values[column], x + padding, y + 11);
      });
      y += cellHeight + gap;
    }
  }

  function addSection(title, rows) {
    ensureSpace(19);
    drawSectionHeading(title);

    rows.forEach(([label, rawValue]) => {
      document.setFont('helvetica', 'normal');
      document.setFontSize(9.5);
      const valueLines = document.splitTextToSize(
        pdfText(rawValue),
        contentWidth - labelWidth - 4
      );
      document.setFont('helvetica', 'bold');
      document.setFontSize(8.5);
      const labelLines = document.splitTextToSize(pdfText(label), labelWidth - 2);
      const rowHeight = Math.max(
        7,
        valueLines.length * ROW_LINE_HEIGHT,
        labelLines.length * ROW_LINE_HEIGHT
      ) + 2;
      if (y + rowHeight > pageHeight - PAGE_MARGIN - FOOTER_SPACE) {
        addPage();
        drawSectionHeading(`${title} - continued`);
      }

      document.setFont('helvetica', 'bold');
      document.setFontSize(8.5);
      document.setTextColor(...COLORS.muted);
      document.text(labelLines, PAGE_MARGIN + 1, y + 3.5);
      document.setFont('helvetica', 'normal');
      document.setFontSize(9.5);
      document.setTextColor(...COLORS.ink);
      document.text(valueLines, PAGE_MARGIN + labelWidth, y + 3.5);
      y += rowHeight;
      document.setDrawColor(...COLORS.line);
      document.line(PAGE_MARGIN + labelWidth, y, pageWidth - PAGE_MARGIN, y);
      y += 2;
    });
    y += 4;
  }

  const executionStatus = job?.execution_mode === 'simulated_adapter'
    ? 'SIMULATED - no device writes were performed'
    : job?.execution_mode === 'dry_run'
      ? 'DRY RUN - no disk writes were performed'
      : job?.execution_mode === 'controlled_test_file'
        ? 'CONTROLLED TEST ARTIFACT - not a device sanitization'
        : job?.execution_status || 'Not recorded';
  const verificationStatus = verification
    ? `${verification.outcome || 'unknown'}; coverage ${Number(verification.coverage_pct || 0).toFixed(1)}%; sampled sectors ${verification.sampled_sectors || 0}`
    : certificate.verification_summary;
  const forensicStatus = manifestOnly
    ? `Generated manifest only. Source media was not read. Coverage: ${Number(evidence.coverage_pct || 0).toFixed(1)}%. Its SHA-256 describes the manifest, not media contents.`
    : evidence
      ? `${evidence.acquisition_scope || 'Unspecified'} evidence record; coverage ${Number(evidence.coverage_pct || 0).toFixed(1)}%; source ${evidence.source_path || 'not recorded'}.`
      : 'No forensic evidence record is available.';
  const riskStatus = risk?.abstained
    ? `ABSTAINED - ${risk.decision_state || 'INSUFFICIENT_EVIDENCE'}. No risk class was issued. ${risk.abstention_reason || ''}`
    : risk
      ? `${risk.decision_state || 'Assessment recorded'}; risk class ${risk.predicted_risk_class || 'not assigned'}.`
      : certificate.ai_risk_summary;
  const limitations = [
    certificate.limitations,
    manifestOnly && 'Demo evidence is a generated manifest; no source media was acquired or read.',
    simulatedExecution && 'Sanitization was simulated. This record does not establish that device data was erased.',
    risk?.abstained && 'The risk model abstained; its unissued candidate is not a validated forensic conclusion.',
  ].filter(Boolean).join(' ');

  drawFirstPageHeader();
  drawSectionHeading('Document control');
  addMetadata([
    ['Certificate ID', certificate.certificate_id],
    ['Case ID', certificate.case_id],
    ['Device ID', certificate.device_id],
    ['Issued by', certificate.issued_by],
    ['Issued at', certificate.issued_at],
    ['Report status', recordBadge],
    ['Model version', certificate.model_version],
    ['Policy version', certificate.policy_version],
    ['Snapshot SHA-256', certificate.snapshot_hash],
  ]);
  addSection('1. Sanitization execution', [
    ['Recorded status', executionStatus],
    ['Execution mode', job?.execution_mode],
    [
      'Policy method recommendation',
      caseBundle?.policy_decision?.recommended_method
        ? `Recommendation only; not evidence of execution. ${caseBundle.policy_decision.recommended_method}`
        : 'Not recorded',
    ],
    ['Target confirmed', job ? String(Boolean(job.target_confirmed)) : 'Not recorded'],
  ]);
  addSection('2. Verification findings', [
    ['Result and coverage', verificationStatus],
    ['Interpretation', verification?.outcome === 'passed' && !simulatedExecution
      ? 'A verification result was recorded; consult the procedure and coverage.'
      : 'Sanitization is not verified by this record.'],
    ['Recorded limitations', verification?.limitations],
  ]);
  addSection('3. Forensic evidence', [
    ['Evidence status', forensicStatus],
    ['Evidence ID', evidence?.evidence_id],
    ['Acquisition scope', evidence?.acquisition_scope],
    ['SHA-256', evidence?.sha256_hash],
    ['Media hash verified', manifestOnly
      ? 'No - digest is for generated manifest metadata only'
      : String(Boolean(evidence?.hash_verified))],
    ['Evidence quality gate', caseBundle?.evidence_quality?.hard_gate_status],
  ]);
  addSection('4. Risk assessment', [
    ['Decision', riskStatus],
    ['Risk class', risk?.abstained ? 'Not assigned (model abstained)' : risk?.predicted_risk_class],
    ['Evidence gate', caseBundle?.evidence_quality?.hard_gate_status],
    ['Recommended next action', risk?.recommended_next_action],
  ]);
  addSection('5. Limitations and provenance', [
    ['Important limitations', limitations],
    ['Snapshot SHA-256', certificate.snapshot_hash],
  ]);

  const totalPages = document.getNumberOfPages();
  for (let page = 1; page <= totalPages; page += 1) {
    document.setPage(page);
    document.setDrawColor(...COLORS.line);
    document.line(PAGE_MARGIN, pageHeight - 14, pageWidth - PAGE_MARGIN, pageHeight - 14);
    document.setFont('helvetica', 'normal');
    document.setFontSize(7.5);
    document.setTextColor(...COLORS.muted);
    document.text('ASVRF operational record - not a third-party certification', PAGE_MARGIN, pageHeight - 8);
    document.text(
      `${certificateId}  |  Page ${page} of ${totalPages}`,
      pageWidth - PAGE_MARGIN,
      pageHeight - 8,
      { align: 'right' }
    );
  }

  document.save(`${safeFileName(certificate.certificate_id)}.pdf`);
}
