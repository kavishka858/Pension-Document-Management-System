document.addEventListener("DOMContentLoaded", async () => {
  const user = requireAuth(["administrator"]);
  if (!user) return;
  document.getElementById("administratorName").textContent = user.full_name;
  document.getElementById("logoutBtn").addEventListener("click", handleLogout);
  document.getElementById("createUserForm").addEventListener("submit", createAccount);
  document.getElementById("refreshAudit").addEventListener("click", loadAudit);
  await Promise.all([loadUsers(), loadAudit()]);
});

async function loadUsers() {
  try {
    const users = await api.getUsers();
    const rows = document.getElementById("userRows");
    rows.replaceChildren();
    for (const user of users) {
      const row = document.createElement("tr");
      for (const value of [user.full_name, user.nic_number, user.department, user.role, user.is_active ? "Active" : "Disabled"]) {
        const cell = document.createElement("td");
        cell.textContent = value || "—";
        row.appendChild(cell);
      }
      const actions = document.createElement("td");
      if (user.role !== "administrator") {
        const role = document.createElement("select");
        role.className = "form-control compact-select";
        for (const option of ["applicant", "verifier", "supervisor"]) {
          const entry = document.createElement("option");
          entry.value = option;
          entry.textContent = option;
          entry.selected = user.role === option;
          role.appendChild(entry);
        }
        role.addEventListener("change", () => updateAccount(user.id, { role: role.value }));
        const active = document.createElement("button");
        active.type = "button";
        active.className = "btn btn-xs btn-outline-dark";
        active.textContent = user.is_active ? "Disable" : "Enable";
        active.addEventListener("click", () => updateAccount(user.id, { is_active: !user.is_active }));
        actions.append(role, active);
      } else {
        actions.textContent = "Protected";
      }
      row.appendChild(actions);
      rows.appendChild(row);
    }
  } catch (error) {
    showAlert(document.getElementById("systemAlert"), error.message, "error");
  }
}

async function createAccount(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = document.getElementById("createUserButton");
  button.disabled = true;
  try {
    await api.createUser({
      nic_number: document.getElementById("newNic").value.trim(),
      full_name: document.getElementById("newName").value.trim(),
      department: document.getElementById("newDepartment").value.trim(),
      role: document.getElementById("newRole").value,
      password: document.getElementById("newPassword").value,
    });
    form.reset();
    showAlert(document.getElementById("systemAlert"), "Staff account created.", "info");
    await Promise.all([loadUsers(), loadAudit()]);
  } catch (error) {
    showAlert(document.getElementById("systemAlert"), error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function updateAccount(userId, changes) {
  try {
    await api.updateUser(userId, changes);
    showAlert(document.getElementById("systemAlert"), "Account updated.", "info");
    await Promise.all([loadUsers(), loadAudit()]);
  } catch (error) {
    showAlert(document.getElementById("systemAlert"), error.message, "error");
    await loadUsers();
  }
}

async function loadAudit() {
  try {
    const logs = await api.getAuditLogs();
    const rows = document.getElementById("auditRows");
    rows.replaceChildren();
    for (const log of logs) {
      const row = document.createElement("tr");
      for (const value of [
        log.timestamp ? new Date(log.timestamp).toLocaleString() : "—",
        log.actor_id || "System",
        log.role,
        log.action,
        log.target_id,
        log.remarks,
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value || "—";
        row.appendChild(cell);
      }
      rows.appendChild(row);
    }
  } catch (error) {
    showAlert(document.getElementById("systemAlert"), error.message, "error");
  }
}
