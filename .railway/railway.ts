import { defineRailway, github, postgres, project, service } from "railway/iac";

const source = github("Xavier308/repara-ai", { branch: "main" });
const build = { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" } as const;

export default defineRailway(() => {
  // La imagen de Postgres de Railway ya trae pgvector y pg_trgm.
  const db = postgres("postgres");
  const env = { DATABASE_URL: db.env.DATABASE_URL };

  const web = service("web", {
    source,
    build,
    env,
    preDeploy: "alembic upgrade head",
    healthcheck: "/api/health",
    healthcheckTimeout: 60,
  });

  const worker = service("worker", {
    source,
    build,
    env,
    start: "python -m repara.worker",
  });

  return project("repara-ai", { resources: [db, web, worker] });
});
