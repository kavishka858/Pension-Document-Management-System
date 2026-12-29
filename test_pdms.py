import io
import hashlib
import unittest

import mongomock
from mongomock.gridfs import enable_gridfs_integration
from werkzeug.security import generate_password_hash

from backend.app import create_app


enable_gridfs_integration()


class TestPDMS(unittest.TestCase):
    def setUp(self):
        self.mongo = mongomock.MongoClient()
        self.app = create_app(
            {
                "TESTING": True,
                "JWT_SECRET_KEY": "test-secret-key-with-at-least-thirty-two-characters",
                "SECRET_KEY": "test-session-secret",
                "MONGO_CLIENT": self.mongo,
                "MONGO_DB_NAME": "pdms_tests",
                "BOOTSTRAP_ADMIN_NIC": "PDMSADMIN",
                "BOOTSTRAP_ADMIN_PASSWORD": "A-strong-test-password-2026!",
                "MAX_FILE_SIZE": 5 * 1024 * 1024,
                "MAX_CONTENT_LENGTH": 5 * 1024 * 1024 + 64 * 1024,
            }
        )
        self.client = self.app.test_client()
        self.db = self.mongo["pdms_tests"]
        self.admin = self._insert_user("PDMSVERIFIER", "verifier")
        self.supervisor = self._insert_user("PDMSSUPERVISOR", "supervisor")

    def tearDown(self):
        self.mongo.close()

    def _insert_user(self, nic, role):
        return self.db.users.insert_one(
            {
                "nic_number": nic,
                "full_name": role.title(),
                "password_hash": generate_password_hash("A-strong-test-password-2026!", method="scrypt"),
                "role": role,
                "department": "Pension Department",
                "is_active": True,
            }
        ).inserted_id

    def _login(self, nic, password="A-strong-test-password-2026!"):
        response = self.client.post("/api/auth/login", json={"nic_number": nic, "password": password})
        self.assertEqual(response.status_code, 200, response.get_json())
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    def _register_applicant(self, nic="199812345678"):
        response = self.client.post(
            "/api/auth/register",
            json={
                "nic_number": nic,
                "full_name": "S. B. Alwis",
                "password": "A-strong-applicant-password-2026!",
                "service_id": "SLAS-2026-001",
                "department": "Civil Administration",
                "retirement_date": "2027-06-30",
                "role": "administrator",
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        self.assertEqual(response.get_json()["user"]["role"], "applicant")
        return response.get_json()

    def _upload_pdf(self, headers, document_type, filename=None, data=None):
        filename = filename or f"{document_type.lower()}.pdf"
        data = data if data is not None else b"%PDF-1.4\nPDMS test file\n%%EOF\n"
        return self.client.post(
            "/api/applications/upload-document",
            headers=headers,
            data={
                "doc_type": document_type,
                "file": (io.BytesIO(data), filename, "application/pdf"),
            },
            content_type="multipart/form-data",
        )

    def test_application_verification_resubmission_and_gridfs_stream(self):
        registration = self._register_applicant()
        applicant_headers = {"Authorization": f"Bearer {registration['access_token']}"}
        application = self.client.get("/api/applications/me", headers=applicant_headers).get_json()
        self.assertEqual(application["submission_status"], "Draft")
        self.assertEqual(application["service_id"], "SLAS-2026-001")

        rejected_file = self._upload_pdf(
            applicant_headers,
            "NIC",
            "spoofed.pdf",
            b"MZ\x90\x00This is not a PDF",
        )
        self.assertEqual(rejected_file.status_code, 400)

        required_types = ["NIC", "Birth_Certificate", "Service_Record", "Appointment_Letter"]
        for document_type in required_types:
            response = self._upload_pdf(applicant_headers, document_type)
            self.assertEqual(response.status_code, 200, response.get_json())

        application = self.client.get("/api/applications/me", headers=applicant_headers).get_json()
        document_id = next(item["doc_id"] for item in application["uploaded_documents"] if item["type"] == "NIC")
        stream = self.client.get(f"/api/documents/{document_id}/stream", headers=applicant_headers)
        self.assertEqual(stream.status_code, 200)
        self.assertIn(b"%PDF-1.4", stream.data)
        self.assertEqual(stream.headers["X-Content-Type-Options"], "nosniff")

        submitted = self.client.post("/api/applications/submit", headers=applicant_headers)
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.get_json()["submission_status"], "Submitted")

        verifier_headers = self._login("PDMSVERIFIER")
        queue = self.client.get("/api/verifier/applications", headers=verifier_headers)
        self.assertEqual(queue.status_code, 200)
        application_id = queue.get_json()[0]["id"]

        missing_remarks = self.client.post(
            f"/api/verifier/applications/{application_id}/documents/{document_id}/decision",
            headers=verifier_headers,
            json={"decision": "rejected", "remarks": "  "},
        )
        self.assertEqual(missing_remarks.status_code, 400)

        rejected = self.client.post(
            f"/api/verifier/applications/{application_id}/documents/{document_id}/decision",
            headers=verifier_headers,
            json={"decision": "rejected", "remarks": "Upload a clearer NIC scan."},
        )
        self.assertEqual(rejected.status_code, 200, rejected.get_json())
        self.assertEqual(rejected.get_json()["submission_status"], "Resubmission Required")

        replacement = self._upload_pdf(applicant_headers, "NIC", "nic-replacement.pdf")
        self.assertEqual(replacement.status_code, 200, replacement.get_json())
        new_nic = next(item for item in replacement.get_json()["uploaded_documents"] if item["type"] == "NIC")
        self.assertEqual(new_nic["verification_status"], "Pending")
        self.assertEqual(new_nic["history"][0]["comments"], "Upload a clearer NIC scan.")
        self.assertEqual(self.client.post("/api/applications/submit", headers=applicant_headers).status_code, 200)

        refreshed = self.client.get("/api/verifier/applications", headers=verifier_headers).get_json()[0]
        for document in refreshed["uploaded_documents"]:
            decision = self.client.post(
                f"/api/verifier/applications/{application_id}/documents/{document['doc_id']}/decision",
                headers=verifier_headers,
                json={"decision": "approved", "remarks": "Verified against the submitted record."},
            )
            self.assertEqual(decision.status_code, 200, decision.get_json())
        self.assertEqual(decision.get_json()["submission_status"], "Verified")

        supervisor_headers = self._login("PDMSSUPERVISOR")
        analytics = self.client.get("/api/supervisor/analytics", headers=supervisor_headers)
        self.assertEqual(analytics.status_code, 200)
        self.assertEqual(analytics.get_json()["verified"], 1)
        self.assertEqual(
            self.client.get("/api/documents/" + new_nic["doc_id"] + "/stream", headers=supervisor_headers).status_code,
            200,
        )

        notifications = self.client.get("/api/applications/notifications", headers=applicant_headers)
        self.assertEqual(notifications.status_code, 200)
        self.assertTrue(any("clearer NIC scan" in item["message"] for item in notifications.get_json()))

    def test_rbac_account_management_and_immutable_audit_api(self):
        registration = self._register_applicant()
        applicant_headers = {"Authorization": f"Bearer {registration['access_token']}"}
        self.assertEqual(self.client.get("/api/system/audit-logs", headers=applicant_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/verifier/applications", headers=applicant_headers).status_code, 403)
        document = self._upload_pdf(applicant_headers, "NIC").get_json()["uploaded_documents"][0]

        admin_headers = self._login("PDMSADMIN", "A-strong-test-password-2026!")
        self.assertEqual(
            self.client.get(
                f"/api/documents/{document['doc_id']}/stream",
                headers=admin_headers,
            ).status_code,
            403,
        )
        created = self.client.post(
            "/api/system/users",
            headers=admin_headers,
            json={
                "nic_number": "199912345678",
                "full_name": "New Verifier",
                "password": "A-new-strong-verifier-password!",
                "role": "verifier",
                "department": "Pension Department",
            },
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        user_id = created.get_json()["id"]

        changed = self.client.patch(
            f"/api/system/users/{user_id}",
            headers=admin_headers,
            json={"role": "supervisor"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.get_json()["role"], "supervisor")

        logs = self.client.get("/api/system/audit-logs?limit=50", headers=admin_headers)
        self.assertEqual(logs.status_code, 200)
        actions = {entry["action"] for entry in logs.get_json()}
        self.assertIn("login", actions)
        self.assertIn("user_created", actions)
        self.assertIn("user_role_changed", actions)
        self.assertEqual(self.client.delete("/api/system/audit-logs", headers=admin_headers).status_code, 405)

    def test_size_limit_and_authentication_are_enforced(self):
        self.assertEqual(self.client.get("/api/applications/me").status_code, 401)
        registration = self._register_applicant()
        headers = {"Authorization": f"Bearer {registration['access_token']}"}
        too_large = b"%PDF-1.4\n" + (b"x" * (5 * 1024 * 1024))
        response = self._upload_pdf(headers, "NIC", "large.pdf", too_large)
        self.assertEqual(response.status_code, 400)
        self.assertIn("5 MB", response.get_json()["detail"])

    def test_jpeg_and_png_are_accepted_but_mismatched_extensions_are_rejected(self):
        registration = self._register_applicant()
        headers = {"Authorization": f"Bearer {registration['access_token']}"}
        samples = [
            (
                "NIC",
                "nic-scan.png",
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89",
            ),
            (
                "Birth_Certificate",
                "birth-scan.jpeg",
                b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9",
            ),
        ]
        for document_type, filename, content in samples:
            response = self.client.post(
                "/api/applications/upload-document",
                headers=headers,
                data={"doc_type": document_type, "file": (io.BytesIO(content), filename)},
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 200, response.get_json())

        mismatch = self._upload_pdf(headers, "Service_Record", "spoofed.png")
        self.assertEqual(mismatch.status_code, 400)

    def test_applicant_cannot_stream_another_applicants_document(self):
        owner = self._register_applicant("199812345678")
        other = self._register_applicant("199912345678")
        owner_headers = {"Authorization": f"Bearer {owner['access_token']}"}
        other_headers = {"Authorization": f"Bearer {other['access_token']}"}
        uploaded = self._upload_pdf(other_headers, "NIC")
        self.assertEqual(uploaded.status_code, 200, uploaded.get_json())
        file_id = next(
            item["doc_id"]
            for item in uploaded.get_json()["uploaded_documents"]
            if item["type"] == "NIC"
        )
        self.assertEqual(self.client.get(f"/api/documents/{file_id}/stream").status_code, 401)
        denied = self.client.get(f"/api/documents/{file_id}/stream", headers=owner_headers)
        self.assertEqual(denied.status_code, 403)

    def test_frontend_routes_are_served_by_the_flask_factory(self):
        for path in ("/", "/portal.html", "/admin.html", "/supervisor.html", "/system-admin.html", "/js/api.js"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            response.close()

    def test_auth_endpoints_reject_non_object_json_bodies(self):
        response = self.client.post("/api/auth/register", json=["not", "an", "object"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["detail"], "A JSON object is required.")

    def test_legacy_passwords_upgrade_and_legacy_roles_normalize_on_login(self):
        password = "Legacy-user-password-2026!"
        old_hash = hashlib.sha256(("pdms_salt_2026_" + password).encode("utf-8")).hexdigest()
        user_id = self.db.users.insert_one(
            {
                "nic_number": "199812345679",
                "full_name": "Migrated Applicant",
                "password_hash": old_hash,
                "role": "officer",
                "department": "Civil Administration",
                "is_active": True,
            }
        ).inserted_id
        response = self.client.post(
            "/api/auth/login",
            json={"nic_number": "199812345679", "password": password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["role"], "applicant")
        upgraded = self.db.users.find_one({"_id": user_id})
        self.assertTrue(upgraded["password_hash"].startswith("scrypt:"))
        self.assertEqual(upgraded["role"], "applicant")


if __name__ == "__main__":
    unittest.main()
