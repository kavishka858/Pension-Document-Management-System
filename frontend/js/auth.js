const rolePages = {
  applicant: "portal.html",
  verifier: "admin.html",
  supervisor: "supervisor.html",
  administrator: "system-admin.html",
};

function requireAuth(allowedRoles = []) {
  const token = api.getToken();
  const user = api.getUser();
  if (!token || !user) {
    window.location.replace("index.html");
    return null;
  }
  if (allowedRoles.length && !allowedRoles.includes(user.role)) {
    window.location.replace(rolePages[user.role] || "index.html");
    return null;
  }
  return user;
}

function handleLogout() {
  api.clearSession();
  window.location.replace("index.html");
}

function redirectForRole(role) {
  window.location.replace(rolePages[role] || "index.html");
}

function showAlert(container, message, type = "info") {
  container.replaceChildren();
  const alert = document.createElement("div");
  alert.className = `alert alert-${type}`;
  alert.textContent = message;
  container.appendChild(alert);
}
