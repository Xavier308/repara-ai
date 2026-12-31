import { bucket, defineRailway, github, postgres, preserve, project, ref, service } from "railway/iac";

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

  const web = service("web", {
    source,
    build,
    env: {
      DATABASE_URL: db.env.DATABASE_URL,
      BUCKET_NAME: ref(files, "BUCKET"),
      BUCKET_ENDPOINT: ref(files, "ENDPOINT"),
      BUCKET_REGION: ref(files, "REGION"),
      BUCKET_ACCESS_KEY_ID: ref(files, "ACCESS_KEY_ID"),
      BUCKET_SECRET_ACCESS_KEY: ref(files, "SECRET_ACCESS_KEY"),
      JWT_SECRET: { generator: "${{secret(64)}}", isSealed: true },
      CLIENT_IP_HEADER: "X-Real-IP",
      // Se pone a mano en el panel de Railway. Sin ella no se verifican los emails.
      EMAILIT_API_KEY: preserve(),
      // Igual. Sin ella los manuales se leen, pero sin índice ni resúmenes.
      OPENROUTER_API_KEY: preserve(),
      // Un nombre nuevo corre una vez la evaluación del asistente. Ver backend/repara/evaluation.
      EVALUATION: preserve(),
    },
    preDeploy: "sh release.sh",
    healthcheck: "/api/health",
    healthcheckTimeout: 90,
    // Se duerme sin uso y despierta con la siguiente visita. Ver backend/repara/worker.py.
    deploy: { sleepApplication: true },
  });

  return project("repara-ai", { resources: [db, files, web] });
});
