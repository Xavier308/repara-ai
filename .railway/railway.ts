import { bucket, defineRailway, github, postgres, project, ref, service } from "railway/iac";

const source = github("Xavier308/repara-ai", { branch: "main" });
const build = { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" } as const;

export default defineRailway(() => {
  // La imagen de Postgres de Railway ya trae pgvector y pg_trgm.
  const db = postgres("postgres");

  const files = bucket("files", {
    region: "iad",
    // Cualquier origen puede intentar subir, pero cada subida exige una firma de la API
    // que fija el nombre, el tipo y el tamaño del archivo.
    corsRules: [{ origins: ["*"], methods: ["POST"], maxAgeSeconds: 3600 }],
  });

  const env = {
    DATABASE_URL: db.env.DATABASE_URL,
    BUCKET_NAME: ref(files, "BUCKET"),
    BUCKET_ENDPOINT: ref(files, "ENDPOINT"),
    BUCKET_REGION: ref(files, "REGION"),
    BUCKET_ACCESS_KEY_ID: ref(files, "ACCESS_KEY_ID"),
    BUCKET_SECRET_ACCESS_KEY: ref(files, "SECRET_ACCESS_KEY"),
  };

  const web = service("web", {
    source,
    build,
    env: {
      ...env,
      JWT_SECRET: { generator: "${{secret(64)}}", isSealed: true },
      CLIENT_IP_HEADER: "X-Real-IP",
    },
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

  return project("repara-ai", { resources: [db, files, web, worker] });
});
