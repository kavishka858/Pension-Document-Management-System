let applications = [];
let selectedApplicationId = null;
let selectedDocument = null;
let activeFilter = "All";
let activeSearch = "";
let previewObjectUrl = null;
let previewRequestId = 0;

document.addEventListener("DOMContentLoaded", async () => {
  const user = requireAuth(["verifier"]);
  if (!user) return;
  document.getElementById("adminName").textContent = user.full_name;
  document.getElementById("logoutBtn").addEventListener("click", handleLogout);
  document.getElementById("queueSearch").addEventListener("input", (event) => {
    activeSearch = event.target.value.trim().toLocaleLowerCase();
    renderQueue();
  });
  document.querySelectorAll(".filter-btn").forEach((button) => {
    button.addEventListener("click", () => {
      activeFilter = button.dataset.filter;
      document.querySelectorAll(".filter-btn").forEach((item) => item.classList.toggle("active", item === button));
      renderQueue();
    });
  });
  document.getElementById("evaluationCard").addEventListener("submit", saveDecision);
  window.addEventListener("beforeunload", releasePreview);
  await loadQueue();
});

async function loadQueue() {
  try {
    applications = await api.getVerifierQueue();
    renderQueue();
    const selected = applications.find((application) => application.id === selectedApplicationId);
    if (selected) selectApplication(selected.id);
    else if (applications.length) selectApplication(applications[0].id);
    else clearWorkspace();
  } catch (error) {
    showAlert(document.getElementById("adminAlertContainer"), error.message, "error");
  }
}

function renderQueue() {
  const filtered = applications.filter((application) => {
    const statusMatches = activeFilter === "All" || application.submission_status === activeFilter;
    const searchable = [
      application.applicant_name,
      application.applicant_nic,
      application.service_id,
      application.department,
    ].join(" ").toLocaleLowerCase();
    return statusMatches && searchable.includes(activeSearch);
  });

  const list = document.getElementById("queueList");
  list.replaceChildren();
  if (!filtered.length) {
    const empty = document.createElement("li");
    empty.className = "queue-item queue-empty";
    empty.textContent = applications.length ? "No applications match this filter." : "The verification queue is empty.";
    list.appendChild(empty);
  }

  for (const application of filtered) {
    const item = document.createElement("li");
    item.className = `queue-item${application.id === selectedApplicationId ? " active" : ""}`;
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    item.addEventListener("click", () => selectApplication(application.id));
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectApplication(application.id);
      }
    });

    const row = document.createElement("div");
    row.className = "queue-item-meta";
    const name = document.createElement("span");
    name.className = "applicant-name";
    name.textContent = application.applicant_name || "Applicant";
    const priority = document.createElement("span");
    priority.className = "priority-badge";
    priority.textContent = `Priority ${application.priority_index ?? "—"}`;
    row.append(name, priority);

    const details = document.createElement("p");
    details.className = "queue-item-details";
    details.textContent = `NIC: ${application.applicant_nic || "—"} · ${application.service_id || "No service ID"}`;
    const status = createStatusBadge(application.submission_status);
    item.append(row, details, status);
    list.appendChild(item);
  }

  document.getElementById("statPending").textContent = applications.length;
  document.getElementById("statReview").textContent =
    applications.filter((application) => application.submission_status === "Under Review").length;
  document.getElementById("statTotal").textContent = applications.length;
}

function selectApplication(applicationId) {
  const application = applications.find((item) => item.id === applicationId);
  if (!application) return;
  selectedApplicationId = applicationId;
  selectedDocument = null;
  renderQueue();
  document.getElementById("workspaceTitle").textContent = application.applicant_name || "Applicant";
  document.getElementById("workspaceDescription").textContent =
    `${application.applicant_nic || "NIC not provided"} · Service ID ${application.service_id || "not provided"} · ${application.department || ""}`;
  document.getElementById("appStatusTag").replaceWith(createStatusBadge(application.submission_status, "appStatusTag"));

  const details = document.getElementById("applicationDetails");
  details.replaceChildren();
  for (const [label, value] of [
    ["Department", application.department],
    ["Retirement date", application.retirement_date],
    ["Submitted", application.updated_at ? new Date(application.updated_at).toLocaleString() : "—"],
  ]) {
    const item = document.createElement("p");
    item.textContent = `${label}: ${value || "—"}`;
    details.appendChild(item);
  }
  renderDocumentTabs(application);
}

function renderDocumentTabs(application) {
  const tabs = document.getElementById("docSelector");
  tabs.replaceChildren();
  const docs = [
    ...(application.uploaded_documents || []),
    ...(application.legacy_documents || []).map((document) => ({ ...document, legacy: true })),
  ];
  if (!docs.length) {
    renderPreviewPlaceholder("No documents have been uploaded.");
    document.getElementById("evaluationCard").hidden = true;
    return;
  }
  if (!selectedDocument || !docs.some((document) => document.doc_id === selectedDocument.doc_id)) {
    selectedDocument = docs[0];
  }
  for (const doc of docs) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `doc-tab status-${doc.verification_status}${doc.doc_id === selectedDocument.doc_id ? " active" : ""}`;
    button.textContent = `${doc.type.replaceAll("_", " ")} · ${doc.verification_status}`;
    button.addEventListener("click", () => {
      selectedDocument = doc;
      renderDocumentTabs(application);
    });
    tabs.appendChild(button);
  }
  void previewSelectedDocument(selectedDocument);
  renderEvaluationForm(selectedDocument);
}

async function previewSelectedDocument(doc) {
  releasePreview();
  const requestId = ++previewRequestId;
  renderPreviewPlaceholder("Loading authorized preview…");
  try {
    const blob = await api.streamDocument(doc.doc_id);
    const objectUrl = URL.createObjectURL(blob);
    if (requestId !== previewRequestId) {
      URL.revokeObjectURL(objectUrl);
      return;
    }
    previewObjectUrl = objectUrl;
    const frame = document.createElement("iframe");
    frame.className = "canvas-iframe";
    frame.title = `Authorized preview of ${doc.file_name}`;
    frame.src = previewObjectUrl;
    const container = document.getElementById("canvasContainer");
    container.replaceChildren(frame);
  } catch (error) {
    if (requestId === previewRequestId) renderPreviewPlaceholder(error.message);
  }
}

function renderEvaluationForm(doc) {
  const form = document.getElementById("evaluationCard");
  const isPending = !doc.legacy && doc.verification_status === "Pending";
  form.hidden = !isPending;
  if (!isPending) return;
  document.getElementById("evalDocTitle").textContent = `${doc.type.replaceAll("_", " ")} — ${doc.file_name}`;
  document.getElementById("feedbackComment").value = "";
  document.getElementById("mandatoryWarning").hidden = true;
  form.querySelectorAll('input[name="decision"]').forEach((input) => { input.checked = false; });
}

async function saveDecision(event) {
  event.preventDefault();
  if (!selectedApplicationId || !selectedDocument) return;
  const selected = document.querySelector('input[name="decision"]:checked');
  const remarks = document.getElementById("feedbackComment").value.trim();
  const warning = document.getElementById("mandatoryWarning");
  if (!selected) {
    showAlert(document.getElementById("adminAlertContainer"), "Choose an approval decision.", "error");
    return;
  }
  if (selected.value === "rejected" && !remarks) {
    warning.hidden = false;
    return;
  }

  const button = document.getElementById("submitEvalBtn");
  button.disabled = true;
  try {
    await api.decideDocument(selectedApplicationId, selectedDocument.doc_id, selected.value, remarks);
    showAlert(document.getElementById("adminAlertContainer"), "Verification decision recorded.", "info");
    await loadQueue();
  } catch (error) {
    showAlert(document.getElementById("adminAlertContainer"), error.message, "error");
  } finally {
    button.disabled = false;
  }
}

function createStatusBadge(status, id = "") {
  const badge = document.createElement("span");
  if (id) badge.id = id;
  const classes = {
    Submitted: "badge-pending",
    "Under Review": "badge-review",
    Verified: "badge-approved",
    "Resubmission Required": "badge-rejected",
    Rejected: "badge-rejected",
  };
  badge.className = `badge ${classes[status] || "badge-draft"}`;
  badge.textContent = status;
  return badge;
}

function renderPreviewPlaceholder(message) {
  const placeholder = document.createElement("p");
  placeholder.className = "canvas-placeholder";
  placeholder.textContent = message;
  document.getElementById("canvasContainer").replaceChildren(placeholder);
}

function clearWorkspace() {
  selectedApplicationId = null;
  selectedDocument = null;
  document.getElementById("workspaceTitle").textContent = "Select an application";
  document.getElementById("workspaceDescription").textContent = "The verification queue is empty.";
  document.getElementById("applicationDetails").replaceChildren();
  document.getElementById("docSelector").replaceChildren();
  document.getElementById("evaluationCard").hidden = true;
  document.getElementById("appStatusTag").replaceWith(createStatusBadge("Waiting", "appStatusTag"));
  releasePreview();
  renderPreviewPlaceholder("Authorized document preview will appear here.");
}

function releasePreview() {
  previewRequestId += 1;
  if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
  previewObjectUrl = null;
}
