const documentChecklist = [
  { type: "NIC", label: "National Identity Card" },
  { type: "Birth_Certificate", label: "Birth Certificate" },
  { type: "Service_Record", label: "Service Record" },
  { type: "Appointment_Letter", label: "Appointment Letter" },
];

let activePreviewUrl = null;
let portalRefreshTimer = null;
let profileDirty = false;
let previewRequestId = 0;

document.addEventListener("DOMContentLoaded", async () => {
  const currentUser = requireAuth(["applicant"]);
  if (!currentUser) return;

  document.getElementById("officerName").textContent = currentUser.full_name;
  document.getElementById("officerNameHeader").textContent = `Pension application — ${currentUser.full_name}`;
  document.getElementById("officerNic").textContent = `NIC: ${currentUser.nic_number}`;
  document.getElementById("officerDept").textContent = `Department: ${currentUser.department || "Not set"}`;
  document.getElementById("logoutBtn").addEventListener("click", handleLogout);
  document.getElementById("closePreviewBtn").addEventListener("click", closeDocumentPreview);
  document.getElementById("previewModal").addEventListener("click", (event) => {
    if (event.target.id === "previewModal") closeDocumentPreview();
  });
  document.getElementById("profileForm").addEventListener("submit", saveProfile);
  document.querySelectorAll("#profileForm input").forEach((input) => {
    input.addEventListener("input", () => { profileDirty = true; });
  });
  document.getElementById("submitAppBtn").addEventListener("click", submitApplication);
  window.addEventListener("beforeunload", () => {
    if (portalRefreshTimer) window.clearInterval(portalRefreshTimer);
    releasePreviewUrl();
  });

  await loadPortalState();
  portalRefreshTimer = window.setInterval(loadPortalState, 15000);
});

async function loadPortalState() {
  try {
    const [application, notifications] = await Promise.all([
      api.getMyApplication(),
      api.getNotifications(),
    ]);
    renderProfile(application);
    renderLifecycleTracker(application);
    renderDocumentMatrix(application);
    renderLegacyDocuments(application.legacy_documents || []);
    renderNotifications(notifications);
  } catch (error) {
    showAlert(document.getElementById("alertContainer"), error.message, "error");
  }
}

function renderProfile(application) {
  const canEdit = ["Draft", "Resubmission Required"].includes(application.submission_status);
  if (!profileDirty || !canEdit) {
    document.getElementById("serviceId").value = application.service_id || "";
    document.getElementById("department").value = application.department || "";
    document.getElementById("retirementDate").value = application.retirement_date || "";
    if (!canEdit) profileDirty = false;
  }
  document.querySelectorAll("#profileForm input").forEach((input) => {
    input.disabled = !canEdit;
  });
  document.getElementById("saveProfileBtn").disabled = !canEdit;
}

function renderLifecycleTracker(application) {
  const status = application.submission_status;
  const statusBadge = document.getElementById("appStatusBadge");
  const badgeClasses = {
    Draft: "badge-draft",
    Submitted: "badge-pending",
    "Under Review": "badge-review",
    "Resubmission Required": "badge-rejected",
    Verified: "badge-approved",
  };
  statusBadge.className = `badge ${badgeClasses[status] || "badge-draft"}`;
  statusBadge.textContent = status;

  const activeStep = {
    Draft: 0,
    Submitted: 1,
    "Under Review": 2,
    "Resubmission Required": 3,
    Verified: 4,
  }[status] ?? 0;
  for (let index = 0; index < 5; index += 1) {
    const step = document.getElementById(`step${index + 1}`);
    step.classList.remove("active", "completed", "rejected");
    if (index < activeStep) step.classList.add("completed");
    else if (index === activeStep) step.classList.add(status === "Resubmission Required" ? "rejected" : "active");
  }

  const uploaded = application.uploaded_documents || [];
  const count = uploaded.length;
  const percentage = Math.round((count / documentChecklist.length) * 100);
  document.getElementById("progressBarFill").style.width = `${percentage}%`;
  document.getElementById("progressText").textContent = `${count} / ${documentChecklist.length} uploaded (${percentage}%)`;

  const canSubmit = ["Draft", "Resubmission Required"].includes(status) && count === documentChecklist.length;
  const submitButton = document.getElementById("submitAppBtn");
  submitButton.hidden = !canSubmit;
  submitButton.disabled = !canSubmit;
}

function renderDocumentMatrix(application) {
  const documentsByType = new Map(
    (application.uploaded_documents || []).map((document) => [document.type, document]),
  );
  const canUpload = ["Draft", "Resubmission Required"].includes(application.submission_status);
  const grid = document.getElementById("matrixGrid");
  grid.replaceChildren();

  for (const item of documentChecklist) {
    const uploaded = documentsByType.get(item.type);
    const card = document.createElement("article");
    card.className = "doc-card";

    const header = document.createElement("div");
    header.className = "doc-header";
    const title = document.createElement("h3");
    title.className = "doc-type-title";
    title.textContent = item.label;
    header.appendChild(title);
    header.appendChild(createStatusBadge(uploaded?.verification_status || "Not Uploaded"));
    card.appendChild(header);

    if (uploaded) {
      const fileInfo = document.createElement("p");
      fileInfo.className = "doc-file-info";
      fileInfo.textContent = `${uploaded.file_name} — ${(uploaded.size / (1024 * 1024)).toFixed(2)} MB`;
      card.appendChild(fileInfo);

      if (uploaded.comments) {
        const remarks = document.createElement("p");
        remarks.className = "rejection-comment-box";
        remarks.textContent = `Verifier remarks: ${uploaded.comments}`;
        card.appendChild(remarks);
      }

      function renderLegacyDocuments(documents) {
        const section = document.getElementById("legacyDocumentsSection");
        const list = document.getElementById("legacyDocuments");
        list.replaceChildren();
        section.hidden = documents.length === 0;
        for (const doc of documents) {
          const item = document.createElement("article");
          item.className = "legacy-document";
          const description = document.createElement("p");
          description.textContent = `${doc.type.replaceAll("_", " ")} — ${doc.file_name} (${doc.verification_status})`;
          const preview = document.createElement("button");
          preview.type = "button";
          preview.className = "btn btn-outline-dark";
          preview.textContent = "Preview historical file";
          preview.addEventListener("click", () => previewDocument(doc, doc.type.replaceAll("_", " ")));
          item.append(description, preview);
          list.appendChild(item);
        }
      }

      const previewButton = document.createElement("button");
      previewButton.type = "button";
      previewButton.className = "btn btn-outline-dark";
      previewButton.textContent = "Preview securely";
      previewButton.addEventListener("click", () => previewDocument(uploaded, item.label));
      card.appendChild(previewButton);
    } else {
      const missing = document.createElement("p");
      missing.className = "doc-file-info";
      missing.textContent = "No document uploaded";
      card.appendChild(missing);
    }

    const uploadLabel = document.createElement("label");
    uploadLabel.className = "upload-dropzone";
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";
    input.disabled = !canUpload;
    input.setAttribute("aria-label", `Upload ${item.label}`);
    input.addEventListener("change", (event) => uploadDocument(event, item));
    const prompt = document.createElement("span");
    prompt.className = "dropzone-text";
    prompt.textContent = uploaded ? "Choose replacement photo or document" : "Choose photo or document";
    uploadLabel.append(prompt, input);
    card.appendChild(uploadLabel);
    grid.appendChild(card);
  }
}

function createStatusBadge(status) {
  const badge = document.createElement("span");
  const classes = {
    Approved: "badge-approved",
    Rejected: "badge-rejected",
    Pending: "badge-pending",
    "Not Uploaded": "badge-draft",
  };
  badge.className = `badge ${classes[status] || "badge-draft"}`;
  badge.textContent = status;
  return badge;
}

async function uploadDocument(event, item) {
  const file = event.target.files?.[0];
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) {
    showAlert(document.getElementById("alertContainer"), "The selected file is larger than 5 MB.", "error");
    event.target.value = "";
    return;
  }
  try {
    await api.uploadDocument(item.type, file);
    showAlert(document.getElementById("alertContainer"), `${item.label} uploaded and awaiting verification.`, "info");
    await loadPortalState();
  } catch (error) {
    showAlert(document.getElementById("alertContainer"), error.message, "error");
  } finally {
    event.target.value = "";
  }
}

async function saveProfile(event) {
  event.preventDefault();
  const button = document.getElementById("saveProfileBtn");
  button.disabled = true;
  try {
    await api.updateMyApplication({
      service_id: document.getElementById("serviceId").value.trim(),
      department: document.getElementById("department").value.trim(),
      retirement_date: document.getElementById("retirementDate").value,
    });
    profileDirty = false;
    document.getElementById("profileSaveStatus").textContent = "Saved";
    showAlert(document.getElementById("alertContainer"), "Application details saved.", "info");
  } catch (error) {
    showAlert(document.getElementById("alertContainer"), error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function submitApplication() {
  const button = document.getElementById("submitAppBtn");
  button.disabled = true;
  try {
    await api.submitApplication();
    showAlert(document.getElementById("alertContainer"), "Application submitted for verification.", "info");
    await loadPortalState();
  } catch (error) {
    showAlert(document.getElementById("alertContainer"), error.message, "error");
    button.disabled = false;
  }
}

function renderNotifications(notifications) {
  const list = document.getElementById("notificationList");
  list.replaceChildren();
  if (!notifications.length) {
    const empty = document.createElement("li");
    empty.className = "notification-item";
    empty.textContent = "No updates yet.";
    list.appendChild(empty);
    return;
  }
  for (const notification of notifications) {
    const item = document.createElement("li");
    item.className = "notification-item";
    item.textContent = `${new Date(notification.created_at).toLocaleString()} — ${notification.message}`;
    list.appendChild(item);
  }
}

async function previewDocument(selectedDocument, label) {
  releasePreviewUrl();
  const requestId = ++previewRequestId;
  try {
    const blob = await api.streamDocument(selectedDocument.doc_id);
    const objectUrl = URL.createObjectURL(blob);
    if (requestId !== previewRequestId) {
      URL.revokeObjectURL(objectUrl);
      return;
    }
    activePreviewUrl = objectUrl;
    document.getElementById("previewModalTitle").textContent = `${label} — ${selectedDocument.file_name}`;
    document.getElementById("previewIframe").src = activePreviewUrl;
    document.getElementById("previewModal").hidden = false;
  } catch (error) {
    if (requestId === previewRequestId) {
      showAlert(document.getElementById("alertContainer"), error.message, "error");
    }
  }
}

function closeDocumentPreview() {
  document.getElementById("previewModal").hidden = true;
  document.getElementById("previewIframe").src = "about:blank";
  releasePreviewUrl();
}

function releasePreviewUrl() {
  previewRequestId += 1;
  if (activePreviewUrl) URL.revokeObjectURL(activePreviewUrl);
  activePreviewUrl = null;
}
