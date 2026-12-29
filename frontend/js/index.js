document.addEventListener("DOMContentLoaded", async () => {
  const alertBox = document.getElementById("alertBox");
  const healthBadge = document.getElementById("healthBadge");
  const isOnline = await api.checkHealth();

  if (isOnline) {
    healthBadge.className = "health-badge health-online";
    healthBadge.textContent = "PDMS Online";
    if (api.getToken() && api.getUser()) {
      try {
        const user = await api.getMe();
        redirectForRole(user.role);
        return;
      } catch {
        api.clearSession();
      }
    }
  } else {
    healthBadge.className = "health-badge health-offline";
    healthBadge.textContent = "Server Offline";
    showAlert(alertBox, "The PDMS server is unavailable. Start MongoDB, then run python run.py.", "warning");
  }

  document.getElementById("loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await api.login(
        document.getElementById("loginNic").value.trim(),
        document.getElementById("loginPassword").value,
      );
      redirectForRole(result.user.role);
    } catch (error) {
      showAlert(alertBox, error.message, "error");
    }
  });

  document.getElementById("registerForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const profile = {
      nic_number: document.getElementById("regNic").value.trim(),
      full_name: document.getElementById("regName").value.trim(),
      department: document.getElementById("regDept").value,
      service_id: document.getElementById("regServiceId").value.trim(),
      retirement_date: document.getElementById("regRetirementDate").value,
      password: document.getElementById("regPassword").value,
    };
    try {
      const result = await api.register(profile);
      redirectForRole(result.user.role);
    } catch (error) {
      showAlert(alertBox, error.message, "error");
    }
  });
});
