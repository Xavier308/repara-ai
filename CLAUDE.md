# Repara AI

Reconstrucción de RepairMate (https://github.com/Xavier308/RepairMate_2025, Django + React) para diagnosticar máquinas con sus manuales. Proyecto de portafolio: un recruiter debe poder crear una cuenta y probarlo. Responde a Xavier en español.

## Stack
- `backend/`: FastAPI, SQLAlchemy 2 async (asyncpg), Alembic, uv. Python 3.13.
- `backend/repara/worker.py`: trabajos en segundo plano, dentro del proceso web, sobre la tabla `jobs`. Entrega al menos una vez, así que los handlers deben ser idempotentes. Un trabajo pesado no debe bloquear el event loop.
- `frontend/`: React + Vite + TypeScript + TanStack Query. FastAPI sirve el build.
- Una sola imagen de Docker y un solo servicio.
- Railway con `.railway/railway.ts`. No crear `railway.json` ni `railway.toml`: Railway los retiró.

## Comandos
Desde `backend/`, con `docker compose up -d db` corriendo:
- `uv run pytest` (usa la base `repara_test`; ver README.es.md)
- `uv run ruff check . && uv run ruff format --check .`
- `uv run alembic upgrade head` y `uv run alembic check`

Desde `frontend/`: `npm run build` (incluye chequeo de tipos).

## Decisiones tomadas
- Equipos con roles (tabla `organizations`). Una máquina es de una persona (`owner_id`) o de un equipo (`org_id`), nunca de ambos.
- Se empieza con datos de ejemplo; no se migra la base vieja.
- Todo en Railway: Postgres con pgvector y Storage Buckets (S3). Sin AWS ni Redis.
- LLM por OpenRouter con modelos de pago baratos. Embeddings locales con `multilingual-e5-small`.
- Una sola librería de íconos: `lucide-react`.

## Reglas
- Los listados van paginados y sin N+1: máximo 5 queries por request, con un test que las cuente.
- Todo acceso a datos filtra por el usuario actual y sus equipos. Un recurso ajeno responde 404; uno del equipo que su rol no deja tocar, 403. Todo endpoint nuevo que escriba va en la lista `writes` de `tests/test_orgs.py`.
- Sin uso, la app no debe generar tráfico (ni consultas periódicas, ni telemetría, ni conexiones abiertas), para que Railway la duerma y no gaste créditos.
- Cada cambio de modelo lleva su migración.
- GitHub Actions está desactivado (solo corre a mano). Antes de cada PR hay que correr todos los comandos de arriba; Railway valida la imagen de Docker al desplegar.
- Trabajar en una rama por fase y abrir un PR; no hacer push directo a `main`.

## Fases
- F0 base (hecha)
- F1 auth, modelo de datos, CRUD y archivos (hecha)
- F2 templates copy-on-write y seed (hecha)
- F3 búsqueda híbrida (hecha)
- F4 pantallas (hecha, antes que la F3)
- Emails (hecha): verificar cuentas y recuperar la contraseña con un código
- F5 lectura de manuales (hecha): texto, OCR e índice de secciones
- F6 asistente con citas (hecha): contesta, cita y propone fallas nuevas
- F8 voz (hecha): preguntar hablando y escuchar un resumen
- F9 equipos, roles, permisos y actividad (hecha)
- F10 registro de reparaciones (hecha)
- F11 etiquetas QR (hecha)
- F12 entrenamiento (hecha): checklist firmado y repaso con preguntas del manual
- F13 panel (hecha)
- F15 botones y cards (hecha): ver `.page.form` y el menú en `Layout.tsx`
- F17 y F18 ejemplos y escenarios (hecha): las fallas de los ejemplos salen de su manual, no de memoria
- F14 montar una máquina con la IA (en curso): hechos el borrador con fuentes, el progreso y las fotos con crédito; falta el manual
- F7 evaluación y README en inglés (hecha). `README.md` es la portada para recruiters; el detalle y los comandos están en `README.es.md`

## Cómo está organizado `backend/repara/`
- `security.py`: contraseñas, JWT, `CurrentUser` y límites por IP (en memoria: un solo proceso web).
- `access.py`: permisos, roles y herencia. Para escribir, siempre `get_writable`, y seguir con la fila que devuelve: si era heredada, es una copia con otro id. Para leer issues de una máquina, `machine_issues` o `visible_issue`.
- `seed/`: templates de ejemplo. Editar `templates.json`; las `key` no se cambian, porque identifican la fila entre deploys.
- `codes.py` y `email.py`: códigos por email con Emailit. Sin `EMAILIT_API_KEY` no se verifica nada. Para enviar, siempre la API por HTTPS: Railway bloquea SMTP. El diseño y los textos están en `email_templates.py`: tablas y estilos en línea, y que se entienda sin imágenes.
- `machines.py`, `files.py`, `auth.py`: endpoints. `schemas.py`: entradas y salidas.
- `manuals.py`: job que copia al bucket los manuales de los templates, desde la `url` de `templates.json`.
- `storage.py`: bucket. Las claves `static/` son fotos que vienen en el código. Borrar una fila de `files` encola el borrado del objeto con un trigger (migración 0002), así que nunca hay que borrar objetos a mano.

## Cómo está organizado `frontend/src/`
- `services/api.ts`: cliente tipado. Reintenta los 502, que es lo que responde Railway mientras la app despierta.
- `i18n.tsx`: todos los textos, en español e inglés. TypeScript falla si falta uno. Nunca mostrar el `detail` de la API: traducir según el status con `errorText`.
- `session.tsx`: sesión y token. `pages/` y `components/`: pantallas y piezas compartidas.
- `index.css`: un solo archivo, con los colores en variables. La placa metálica (`Nameplate`) es la seña de identidad; lo demás se mantiene sobrio.
- `Layout.tsx`: el menú marca Equipos, Ejemplos o Mis máquinas según de quién es la máquina (`useSection`), mirando la consulta `['machine', id]` que ya hizo la pantalla.
- Lo que borra lleva `button quiet small delete` (rojo). Las pantallas de una columna usan la misma caja que las demás, para que el título no salte.
- Las listas (`select`) llevan su propia flecha en `index.css`, para todas. Una contraseña va siempre con `PasswordInput`, que tiene el botón para verla.
- Sin sondeos (`refetchInterval`): impedirían que Railway duerma la app. La única excepción es el progreso de un manual (`Manuals.tsx`), que pregunta solo mientras se está leyendo y con un tope.
- El formulario de una falla guarda todo de una vez con `PUT /api/issues/{id}`.

## Búsqueda (F3)
- `search.py`: `GET /api/search?q=&machine_id=`. Tres puntajes por issue (palabras, escritura y significado) fusionados con RRF; un código exacto va primero. Los permisos salen de `visible_issue`.
- Sin índices GIN ni HNSW a propósito: siempre se filtra por usuario (30 ms con 500 issues propios y 10,000 en total) y HNSW con ese filtro daría resultados incompletos.
- `embeddings.py`: `multilingual-e5-small` cuantizado, con ONNX Runtime directo (FastEmbed no trae ese modelo). `python -m repara.embeddings` lo descarga; en Docker va en su propia etapa. Se carga con la primera búsqueda y se suelta tras 60 s sin uso: el proceso pasa de unos 90 MB a unos 600, y vuelve a unos 160. Sin modelo se busca solo por palabras.
- Un trigger borra el vector al cambiar el texto y encola `embed_issues`. Si se cambia de modelo hay que vaciar `embedding` en una migración y volver a medir `MIN_COSINE` y `MARGIN`.

## Manuales (F5)
- `documents.py`: job `read_document` y `GET /api/files/{id}/reading`. Trabaja por turnos de 60 s y se vuelve a encolar; cada página se guarda al leerla, así que se puede interrumpir. Para que un PDF nuevo se lea hay que llamar a `enqueue_reading`.
- `pdf.py`: abre el PDF en otro proceso, sin las claves de la app, con límite de memoria y de tiempo. Nunca abrir un PDF dentro del proceso web. Usa `pypdfium2`: da el mismo texto que PyMuPDF con la mitad de memoria y sin licencia AGPL.
- Una página con menos de 50 caracteres se considera escaneada y va a Tesseract (300 dpi, `eng+spa`, 1 o 2 s). Máximo 150 por manual y 2,000 páginas en total.
- Un PDF idéntico a otro ya indexado (`Document.sha256`) no se vuelve a leer: `copy_reading` copia sus páginas y secciones, y no cuenta para el límite diario. Tiene que ser igual byte por byte; una edición distinta del mismo manual se procesa completa.
- `manual_check.py`: al terminar de leer un manual, y antes de pagar su índice, mira si es de otra máquina. Con `Document.mismatch` no lo usan ni el asistente ni el repaso ni el entrenamiento hasta que alguien lo confirme (`POST /api/files/{id}/reading/confirm`). Todo lo que lea manuales debe filtrar `~Document.mismatch`. En la duda no avisa. También revisa los PDF copiados de otro idéntico.
- `pdf.fix_accents` arregla PDFs que guardan mal los acentos ("lÌquido"), como el del Vitros 250. Va palabra por palabra, porque una página puede mezclar letras buenas y malas.
- `notices.py`: si un manual va a tardar más de un minuto y su dueño tiene email, `Document.notify` queda en `true`, la pantalla se lo dice y al terminar o fallar sale un email. Se decide una vez, al extraer el texto, para que la pantalla no prometa algo que no pasa.
- Un ejemplo puede tener varios manuales (`manuals` en `templates.json`). Uno sin `url` se copia de un archivo que alguien suba a la app con el mismo `sha256`, en cuanto se lee (así entraron los del Vitros 250).
- `Unreadable` es para lo que no se arregla reintentando (contraseña, PDF dañado, demasiado largo). Los demás errores se reintentan; si se agotan, un trigger pone `failed` con `internal` y el siguiente deploy prueba otra vez.

- `sections.py`: job `index_document`. Hasta 4 llamadas a la vez por job (de 40 páginas o 40,000 caracteres cada una) y avanza `indexed_pages` en la misma transacción que guarda, así que repetirlo no duplica. Si una respuesta se corta o no llega a tiempo, parte sus páginas en dos. Con `Job.priority` se termina un manual antes de seguir con otro, primero el que menos páginas le falten. Si el PDF trae marcadores útiles (`has_outline`), el modelo solo resume.
- `llm.py`: OpenRouter. Modelos en `LLM_MODEL` y `LLM_FALLBACK_MODEL`, nunca `:free`. Toda respuesta se valida: el esquema es una petición, no una garantía. Cada llamada deja en el log los tokens y el costo.
- Límites de gasto: 600,000 caracteres por manual de usuario (2 millones en los de ejemplo), recortando cada página en vez de saltarse páginas, y 10 manuales por usuario al día. Los de ejemplo se indexan una sola vez.
- El seed de cada deploy vuelve a encolar los índices que fallaron o que se quedaron sin hacer por no tener clave.

## Asistente (F6)
- `assistant.py`: `GET`, `POST` y `DELETE /api/machines/{id}/chat`. El modelo recibe el índice de los manuales y tres herramientas de solo lectura, limitadas a esa máquina. `POST` responde JSON por líneas: pasos, y al final la respuesta entera o un error.
- El modelo cita `[M1 p45]` o `[F12]`; `cite` lo cambia por `[[1]]` y quita lo que no se le mostró. Nunca enviar una cita sin comprobar. Por eso la respuesta no va palabra por palabra.
- `propose_issue` no guarda nada: deja un borrador en `ChatMessage.draft` y la pantalla ofrece abrir el formulario ya relleno (`navigate(..., { state: { draft } })`). En un ejemplo, primero lo personaliza.
- `manual_search.py`: busca palabras en las páginas y secciones, con más peso para las raras, y códigos exactos primero.
- El SOP del lugar manda sobre el manual del fabricante. Bajo la última respuesta con citas sale siempre ese recordatorio (lo pone la pantalla, no el modelo), y si el SOP está subido, el asistente lo sigue primero. Pedido por Xavier: no quitarlo.
- Mientras contesta, la pantalla enseña los pasos que el servidor ya terminó, en pasado, y debajo lo que hace ahora. Nunca dejar el último paso como si siguiera en marcha: casi todo el tiempo se va en escribir la respuesta.
- Límites por día en `chat_usage`: 30 preguntas por cuenta, 10 por invitado y 300 entre todos. Si falla, la pregunta se devuelve.
- Los tests usan un modelo de mentira (`tests/test_assistant.py`). La calidad con el real se mide en la F7.

## Voz (F8)
- `frontend/src/voice.ts` graba y lo convierte a WAV de 16 kHz en el navegador, porque cada uno graba en un formato distinto. Dice "te escucho" solo cuando el micrófono ya da señal (en iPhone tarda, y antes se perdían las primeras palabras). Se detiene solo tras un silencio: `voiceDetector` compara con lo alto que habló la persona, porque el teléfono sube el ruido de fondo cuando nadie habla.
- `voice.py`: `POST /api/machines/{id}/transcribe`, con el WAV como cuerpo. Scribe v3 por OpenRouter, con otro modelo de respaldo. No usar Whisper: falla con español e inglés mezclados e inventa "Gracias" en los silencios.
- `POST /api/machines/{id}/chat/{message_id}/speech` lee `ChatMessage.spoken`, un resumen de una a tres frases que el asistente escribe en la última línea (`SPOKEN:`) de cada respuesta. Nunca se lee la respuesta entera. Voces en `llm.VOICES`. No usar `speechSynthesis`: suena robótico.
- Ningún audio se guarda. Hay un máximo por día de grabaciones y de lecturas (`chat_usage`).
- iOS solo deja sonar después de un toque: por eso `unlockSpeech` va en el clic, y siempre con el mismo elemento de audio.

## Equipos (F9)
- `orgs.py`: equipos, miembros e invitaciones. Roles: `admin` (todo), `technician` (edita; borra máquinas o invita solo si el admin le da `can_delete` o `can_invite`) y `learner` (ve y pregunta). Siempre queda al menos un admin.
- La invitación no lleva enlace secreto: la acepta quien entre con ese email, ya verificado. El email es solo un aviso, porque puede caer en spam. Un invitado de la app puede crear equipos, pero no invitar.
- Un mismo ejemplo puede estar personalizado para la persona y para su equipo: al editar una falla heredada hay que enviar `machine_id` (en los archivos, `on_machine_id`).
- `MachineOut.can_edit` y `can_delete` deciden qué botones muestra la pantalla; el servidor lo comprueba igual.
- `activity.py`: qué hizo cada quien, solo para el admin. Todo endpoint que cambie algo de un equipo llama a `record` (o `record_issue`) antes del commit, y su acción lleva un texto en `did` de `i18n.tsx`. Las visitas se anotan una vez por hora.
- "Mis máquinas" (`tab=mine`) son las propias y las de los lugares de ejemplo de la persona; las de un equipo real solo salen en Equipos.
- Los ejemplos salen siempre en su lista; `used_in` dice dónde los usa la persona o sus equipos.
- El chat con el asistente es de cada persona, y en la actividad solo consta que preguntó, también en las máquinas del equipo.

## Reparaciones (F10)
- `repairs.py`: firma quien puede editar la máquina (`admin` y `technician`); un aprendiz solo las ve. Quien firmó corrige o borra lo suyo durante 24 horas (`is_open`), también las fotos. Después solo se añaden notas, que no se editan ni se borran. Regla de Xavier: no relajarla.
- `signed_name`, `signed_email` e `issue_title` son copias a propósito: el registro no cambia aunque la persona se vaya o se edite la falla. `done_at` la elige quien firma; `created_at` no se puede tocar.
- `User.name` es la firma. Lo escribe cada quien, así que el email va siempre al lado.
- El asistente lee el historial con `repair_log` y cita `[R7]`. La pregunta trae la zona horaria del navegador, para decir bien las fechas.

## Etiquetas QR (F11)
- `pages/Labels.tsx` (`/etiquetas?maquina=` o `?equipo=`): se generan en el navegador y se imprimen con `window.print`. El QR lleva `/maquinas/{id}`: no cambiar esa ruta, porque ya habrá etiquetas pegadas. No da acceso a nadie: quien no lo tenga ve un 404.
- Al escanear sin sesión, la portada lo avisa y, al entrar, la app sigue en esa máquina.

## Entrenamiento (F12)
- `training.py`: un checklist por máquina de equipo. Firma `admin` o `technician`, y nadie lo suyo (también lo impide la base). Se deshace durante 24 horas; después queda fijo. Un aprendiz solo ve lo suyo.
- Renovar añade otra fila en `signoffs`; el vencimiento se calcula al leer, con `Machine.training_months`. Quitar una tarea deja sus firmas con `item_id` nulo: salen en "Todas las firmas".
- `import` lee un PDF o una foto (`pdf.read_photo`, en otro proceso) y `suggest` usa el índice de los manuales. Los dos gastan una pregunta del día y no guardan nada: la persona lo revisa.
- `quiz.py`: repaso. Las preguntas son del manual (`quiz_questions.file_id`), así que las de los ejemplos se crean una vez para todos. Cada una trae una frase del manual, y `check` descarta la que no esté en esa página: no quitar esa comprobación. Funciona también en máquinas personales y ejemplos.
- `quiz_memory` es el progreso de cada persona, y es privado: no va en la actividad ni lo ve el admin.

## Panel (F13)
- `dashboard.py` y `pages/Home.tsx` (`/inicio`). Una reparación sigue abierta hasta que se registra otra resuelta de la misma falla; si no decía cuál era, la cierra cualquier otra resuelta de esa máquina.
- `demo.py` crea equipos de ejemplo con datos inventados (`Organization.is_demo` y `scenario`): laboratorio, granja de impresión 3D y planta biofarmacéutica, uno de cada por persona. Máquinas, historial y entrenamiento están en `seed/scenarios.json`, con las `key` de `templates.json`. Las firmas dicen "(ejemplo)" y no son de ninguna cuenta: no quitar esa marca.
- La gráfica es HTML, sin librería. Sus dos colores están validados para daltonismo; si se cambian, hay que volver a comprobarlos.

## Montar una máquina con la IA (F14)
- `research.py`: `POST /api/research` responde JSON por líneas y no guarda nada. Tres búsquedas a la vez con `llm.search` (`openrouter:web_search`, motor Exa) y otra llamada que escribe el borrador.
- Las páginas salen de `annotations`, nunca del texto del modelo. `check` quita toda falla que no señale una de ellas: no quitar esa comprobación.
- Se guarda con `POST /api/machines`, que acepta `issues` y `sources`: todo o nada. `sources` (máquina y falla) solo se pone al crear; editar la falla no lo borra.
- Límites por día en `chat_usage.researches`: 3 por cuenta, 1 por invitado y 20 entre todos. Un fallo técnico se devuelve; "no encontrada" no, porque ya se pagó. El log dice cuánto costó cada una.
- El progreso (`BuildProgress.tsx`) enseña solo eventos que el servidor manda de verdad. No inventar pasos ni porcentajes con un reloj.
- `photos.py`: fotos de las páginas (vista previa, producto y las que nombran el modelo) y de Wikimedia Commons. `look` se las enseña al modelo y quita las que no son la máquina: la vista previa sola suele ser una gráfica o un accesorio. Si nadie puede mirarlas, solo salen las que nombran el modelo. La persona elige; se copia con su crédito (`File.source`) y un enlace para reportarla a `REPORT_EMAIL` (sin esa variable no sale). Lo que se puede copiar va firmado. Son de la cuenta o del equipo: no usarlas en los ejemplos. Excepción de Xavier (2027-01-01), temporal: las siete máquinas añadidas ese día llevan una foto del fabricante con su crédito (`image_source`) hasta que él suba las suyas.
- `web.py`: toda descarga de una dirección ajena pasa por `fetch`, que solo sale a servidores públicos por HTTPS. Nunca `urlopen`.
- El borrador queda en `sessionStorage`, por cuenta, hasta guardarlo o descartarlo.

## Evaluación (F7)
- `evaluation/`: 40 preguntas con la respuesta y la página del manual, 6 de ellas sobre algo que el manual no dice. Corre como jobs, con el `Assistant` real, y no gasta las preguntas de nadie.
- Solo arranca si la variable `EVALUATION` tiene un nombre nuevo, porque gasta créditos (máximo $1). El resultado queda en `GET /api/evaluation`, que es público.
- La página citada se comprueba con código; la respuesta la califica `LLM_FALLBACK_MODEL`. Leer a mano las que fallen antes de publicar un número.
- No ajustar el asistente a estas preguntas sin decirlo: la medida pasaría a ser optimista.

## Pendiente
- La copia de un issue o paso heredado no arrastra archivos. Hoy no importa, porque los templates solo tienen archivos en la máquina.
