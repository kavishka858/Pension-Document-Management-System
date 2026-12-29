class PDMSApiClient {
  constructor() {
    this.baseUrl = window.location.origin;
  }

  getToken() {
    return localStorage.getItem("pdms_token") || "";
  }

  getUser() {
    try {
      return JSON.parse(localStorage.getItem("pdms_user") || "null");
    } catch {
      this.clearSession();
      return null;
    }
  }

  setSession(payload) {
    localStorage.setItem("pdms_token", payload.access_token);
    localStorage.setItem("pdms_user", JSON.stringify(payload.user));
  }

  clearSession() {
    localStorage.removeItem("pdms_token");
    localStorage.removeItem("pdms_user");
  }

  async request(endpoint, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = this.getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    const isFormData = options.body instanceof FormData;
    if (options.body && !isFormData && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    let response;
    try {
      response = await fetch(`${this.baseUrl}${endpoint}`, { ...options, headers });
    } catch {
      throw new Error("Cannot connect to PDMS. Check that the Flask server is running.");
    }

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json") ? await response.json() : {};
    if (!response.ok) {
      if (response.status === 401 && !["/api/auth/login", "/api/auth/register"].includes(endpoint)) {
        this.clearSession();
        if (window.location.pathname !== "/" && !window.location.pathname.endsWith("/index.html")) {
          window.location.replace("index.html");
        }
      }
      throw new Error(payload.detail || `Request failed (${response.status}).`);
    }
    return payload;
  }

  async checkHealth() {
    try {
      const response = await fetch(`${this.baseUrl}/api/health`);
      return response.ok;
    } catch {
      return false;
    }
  }

  async login(nicNumber, password) {
    const result = await this.request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ nic_number: nicNumber, password }),
    });
    this.setSession(result);
    return result;
  }

  async register(profile) {
    const result = await this.request("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(profile),
    });
    this.setSession(result);
    return result;
  }

  getMe() {
    return this.request("/api/auth/me");
  }

  getMyApplication() {
    return this.request("/api/applications/me");
  }

  updateMyApplication(profile) {
    return this.request("/api/applications/me", {
      method: "PUT",
      body: JSON.stringify(profile),
    });
  }

  getDocumentMatrix() {
    return this.request("/api/applications/matrix");
  }

  uploadDocument(documentType, file) {
    const body = new FormData();
    body.append("doc_type", documentType);
    body.append("file", file);
    return this.request("/api/applications/upload-document", { method: "POST", body });
  }

  submitApplication() {
    return this.request("/api/applications/submit", { method: "POST" });
  }

  getNotifications() {
    return this.request("/api/applications/notifications");
  }

  getVerifierQueue() {
    return this.request("/api/verifier/applications");
  }

  decideDocument(applicationId, documentId, decision, remarks) {
    return this.request(
      `/api/verifier/applications/${encodeURIComponent(applicationId)}/documents/${encodeURIComponent(documentId)}/decision`,
      { method: "POST", body: JSON.stringify({ decision, remarks }) },
    );
  }

  async streamDocument(documentId) {
    const response = await fetch(
      `${this.baseUrl}/api/documents/${encodeURIComponent(documentId)}/stream`,
      { headers: { Authorization: `Bearer ${this.getToken()}` } },
    );
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      if (response.status === 401) this.clearSession();
      throw new Error(payload.detail || `Document preview failed (${response.status}).`);
    }
    return response.blob();
  }

  getSupervisorAnalytics() {
    return this.request("/api/supervisor/analytics");
  }

  getVerifiedApplications() {
    return this.request("/api/supervisor/applications");
  }

  getUsers() {
    return this.request("/api/system/users");
  }

  createUser(user) {
    return this.request("/api/system/users", { method: "POST", body: JSON.stringify(user) });
  }

  updateUser(id, changes) {
    return this.request(`/api/system/users/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(changes),
    });
  }

  getAuditLogs(limit = 100) {
    return this.request(`/api/system/audit-logs?limit=${encodeURIComponent(limit)}`);
  }
}

const api = new PDMSApiClient();
