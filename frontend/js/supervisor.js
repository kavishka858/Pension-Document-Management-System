let supervisorPreviewUrl = null;
let supervisorPreviewRequest = 0;

document.addEventListener("DOMContentLoaded", async () => {
  const user = requireAuth(["supervisor"]);
  if (!user) return;
  document.getElementById("supervisorName").textContent = user.full_name;
  document.getElementById("logoutBtn").addEventListener("click", handleLogout);
  document.getElementById("closePreview").addEventListener("click", closeSupervisorPreview);
  document.getElementById("previewModal").addEventListener("click", (event) => {
    if (event.target.id === "previewModal") closeSupervisorPreview();
  });
  window.addEventListener("beforeunload", closeSupervisorPreview);
  try {
    const [analytics, applications] = await Promise.all([
      api.getSupervisorAnalytics(),
      api.getVerifiedApplications(),
    ]);
    document.getElementById("countTotal").textContent = analytics.total;
    document.getElementById("countPending").textContent = analytics.pending;
    document.getElementById("countVerified").textContent = analytics.verified;
    document.getElementById("countReturned").textContent = analytics.rejected;
    renderVerifiedApplications(applications);
  } catch (error) {
    showAlert(document.getElementById("supervisorAlert"), error.message, "error");
  }
});

function renderVerifiedApplications(applications) {
  const body = document.getElementById("verifiedApplications");
  body.replaceChildren();
  document.getElementById("emptyVerified").hidden = applications.length > 0;
  for (const application of applications) {
    const row = document.createElement("tr");
    for (const value of [
      application.applicant_name,
      application.applicant_nic,
      application.service_id,
      application.department,
      application.retirement_date,
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value || "—";
      row.appendChild(cell);
    }
    const documentsCell = document.createElement("td");
    const documentList = document.createElement("div");
    documentList.className = "verified-document-actions";
    const documents = [
      ...(application.uploaded_documents || []),
      ...(application.legacy_documents || []),
    ];
    for (const doc of documents) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-outline-dark btn-xs";
      button.textContent = doc.type.replaceAll("_", " ");
      button.addEventListener("click", () => previewVerifiedDocument(doc));
      documentList.appendChild(button);
    }
    documentsCell.appendChild(documentList);
    row.appendChild(documentsCell);
    body.appendChild(row);
  }
}

async function previewVerifiedDocument(doc) {
  closeSupervisorPreview();
  const requestId = ++supervisorPreviewRequest;
  try {
    const blob = await api.streamDocument(doc.doc_id);
    const objectUrl = URL.createObjectURL(blob);
    if (requestId !== supervisorPreviewRequest) {
      URL.revokeObjectURL(objectUrl);
      return;
    }
    supervisorPreviewUrl = objectUrl;
    document.getElementById("previewTitle").textContent = `Verified — ${doc.file_name}`;
    document.getElementById("previewFrame").src = supervisorPreviewUrl;
    document.getElementById("previewModal").hidden = false;
  } catch (error) {
    if (requestId === supervisorPreviewRequest) {
      showAlert(document.getElementById("supervisorAlert"), error.message, "error");
    }
  }
}

function closeSupervisorPreview() {
  supervisorPreviewRequest += 1;
  const modal = document.getElementById("previewModal");
  if (modal) modal.hidden = true;
  const frame = document.getElementById("previewFrame");
  if (frame) frame.src = "about:blank";
  if (supervisorPreviewUrl) URL.revokeObjectURL(supervisorPreviewUrl);
  supervisorPreviewUrl = null;
}
