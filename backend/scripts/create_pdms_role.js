const databaseName = process.env.MONGO_DB_NAME || "sri_lanka_pdms";
const appDatabase = db.getSiblingDB(databaseName);

appDatabase.createRole({
  role: "pdmsApplication",
  privileges: [
    { resource: { db: databaseName, collection: "users" }, actions: ["find", "insert", "update", "createIndex"] },
    { resource: { db: databaseName, collection: "applications" }, actions: ["find", "insert", "update", "createIndex"] },
    { resource: { db: databaseName, collection: "audit_logs" }, actions: ["find", "insert", "createIndex"] },
    { resource: { db: databaseName, collection: "notifications" }, actions: ["find", "insert", "update", "createIndex"] },
    { resource: { db: databaseName, collection: "fs.files" }, actions: ["find", "insert", "remove", "createIndex"] },
    { resource: { db: databaseName, collection: "fs.chunks" }, actions: ["find", "insert", "remove", "createIndex"] }
  ],
  roles: []
});

print(`Created append-only audit role for database ${databaseName}.`);
