# Repara AI

[English](README.md) | Español

Diagnóstico de máquinas con sus propios manuales: historial de fallas, búsqueda híbrida y un asistente que cita manual y página.

**Estado:** se puede entrar como invitado, personalizar quince máquinas de ejemplo, añadir las propias y seguir cada reparación paso a paso, en español o inglés y desde el teléfono. Los manuales se leen al subirlos, también los escaneados. El asistente contesta preguntas sobre cada máquina citando el manual y la página.

## Arquitectura

```
React (estático) ──► FastAPI + trabajos en segundo plano ──► Postgres (datos, pgvector, cola)
                                     └──► Bucket (fotos y manuales)
```

Un solo servicio, sin Redis. Cuando nadie usa la app no hace consultas y cierra sus conexiones, así que Railway puede dormirla y no gasta créditos. Despierta con la siguiente visita, que tarda unos segundos más.

### Templates

Las máquinas de ejemplo son templates compartidos y de solo lectura. Al personalizar uno se crea **una sola fila** que hereda sus issues por query. Un issue se copia solo cuando el usuario lo edita, así que:

- Nunca aparece la misma máquina dos veces.
- Las mejoras a un template llegan a todos, sin pisar lo que cada uno editó.

Los datos están en `backend/repara/seed/templates.json` y las fotos en `backend/repara/seed/media/`. Se aplican en cada deploy. Los manuales se descargan de su origen al bucket una sola vez.

### Cuentas

Se puede entrar como invitado, sin datos, y guardar la cuenta después con las mismas máquinas. Crear una cuenta y cambiar la contraseña piden un código de 6 dígitos que llega por email:

- La cuenta se crea al confirmar el código, así que nadie ocupa el email de otro.
- Cada código vence en 15 minutos, admite 5 intentos y sirve una sola vez. En la base solo queda su HMAC.
- La respuesta es la misma exista o no la cuenta.
- Cambiar la contraseña cierra las demás sesiones.

Al crear la cuenta llega además un email de bienvenida, desde un job para no retrasar la entrada.

Los emails salen por la API de Emailit. Sin `EMAILIT_API_KEY` las cuentas se crean directo, que es lo cómodo en local.

### Búsqueda

Se busca una falla en todas las máquinas a la vez, en español o en inglés, de tres maneras: por palabras (full-text de Postgres), por parecido al escribir (`pg_trgm`) y por significado (vectores con `pgvector`). Los tres órdenes se juntan con Reciprocal Rank Fusion, y un código de error exacto va siempre primero.

El modelo corre dentro de la app, sin servicios externos. En local es opcional: `uv run python -m repara.embeddings` descarga 135 MB. Sin él se busca solo por palabras.

Con 35 consultas de prueba sobre los ejemplos, la mayoría en español contra textos en inglés, la falla correcta sale primera en 29 y entre las tres primeras en 34. Esas mismas consultas sirvieron para ajustar los límites, así que es una medida optimista.

### Asistente

En cada máquina se puede preguntar en español o inglés. Un modelo de lenguaje, por OpenRouter, trabaja con tres herramientas: buscar en el manual, leer páginas y buscar en las fallas conocidas. Primero mira el índice, luego lee solo las páginas que necesita.

- **Citas comprobadas:** el servidor quita cualquier cita a una página que el modelo no tuvo delante. Cada una abre el PDF en su página.
- Si el manual no lo cubre, debe decirlo. Una respuesta sin citas sale con un aviso.
- Si resuelve algo que no estaba en las fallas conocidas, propone guardarlo. Se abre el formulario relleno y el usuario decide.
- Las herramientas son de solo lectura y se limitan a esa máquina.
- Hay un máximo de preguntas por día, por cuenta y en total.

### Evaluación

`backend/repara/evaluation/questions.json` tiene 40 preguntas sobre seis máquinas, en español e inglés, con la respuesta y la página donde está. Seis no están en el manual: ahí lo correcto es decirlo. Se mide si la respuesta es correcta, si cita la página buena, cuánto tarda y cuánto cuesta.

Para correrla se pone en `EVALUATION` un nombre que no se haya usado, y al desplegar arranca sola. El resultado queda en `/api/evaluation`. Gasta créditos de OpenRouter, con un máximo de un dólar.

En la primera pasada (31 de diciembre de 2026) contestó bien las 34 que están en el manual y en las 6 restantes dijo que no aparecía. En 32 de 34 citó una página de la lista; en las otras dos citó una que repite la misma respuesta y que faltaba en la lista, así que se añadió después. Mediana de 4.9 s y $0.0022 por pregunta. Son preguntas de dato concreto: no miden diagnósticos abiertos.

### Equipos

Varias personas comparten máquinas, manuales y fallas. Cada una tiene un rol:

| Rol | Puede |
|---|---|
| Admin | Todo: invitar, cambiar roles y borrar máquinas |
| Técnico | Añadir y editar máquinas, fallas y manuales. El admin puede dejarle borrar máquinas e invitar |
| Aprendiz | Ver todo y preguntar al asistente |

El servidor comprueba el rol en cada petición. El admin ve un registro de actividad: quién abrió, añadió, editó o borró cada cosa. Una máquina de otro equipo responde como si no existiera.

### Registro de reparaciones

Cada reparación o mantenimiento queda firmado, con fecha y hora, la falla que era, lo que se hizo (se puede dictar), fotos y notas. Quien firma puede corregirlo durante 24 horas; después solo se le añaden notas, para que sirva de evidencia. El asistente también lo consulta: "¿cuándo se cambió esto por última vez?".

### Etiquetas QR

Cada máquina tiene una etiqueta para imprimir y pegar. Al escanearla con la cámara del teléfono se abre su ficha, si la persona tiene acceso.

### Entrenamiento

Cada máquina de un equipo tiene su checklist de competencias: qué se le ha enseñado a cada persona, quién lo firmó y cuándo vence. Si la compañía de la máquina da un checklist, se sube en PDF o foto y la app saca las tareas; si no, propone uno a partir del manual. Siempre lo revisa una persona.

También hay un repaso con preguntas sacadas del manual. Cada pregunta trae la frase y la página que la sostienen, y el servidor descarta las que no puede comprobar. Las que se aciertan vuelven cada vez más espaciadas.

### Panel

Al entrar se ve primero lo que necesita atención: reparaciones sin resolver y entrenamientos vencidos. Después, el trabajo por semana, las fallas que se repiten y las máquinas que más tiempo quitan. Para verlo lleno sin registrar nada, se puede abrir un laboratorio, una granja de impresión 3D o una planta biofarmacéutica de ejemplo, con datos inventados.

### Voz

Para cuando se tienen las manos ocupadas: se toca el micrófono, se habla y la app contesta en voz alta, con la respuesta completa y sus citas en pantalla. En voz alta va solo un resumen breve; el detalle queda en el texto.

El navegador graba y convierte el audio, Scribe v3 lo transcribe (entiende español e inglés mezclados) y Gemini TTS lee el resumen, los dos por OpenRouter y con otro modelo de respaldo. El audio no se guarda.

### Archivos

El navegador sube directo al bucket, sin pasar por la API:

1. `POST /api/files/presign` valida permisos, tipo, tamaño y cuota, y devuelve una firma válida 15 minutos.
2. El navegador envía el archivo al bucket con esa firma.
3. `POST /api/files/{id}/complete` comprueba el contenido y lo hace visible.

Al borrar una máquina, un issue o un paso, un trabajo en segundo plano borra sus archivos del bucket. También limpia las subidas que nunca se confirmaron.

### Lectura de manuales

Al subir un PDF, un trabajo en segundo plano guarda el texto de cada página. Las que son solo una imagen pasan por OCR (Tesseract, en español e inglés), sin servicios externos.

- El PDF se abre en un proceso aparte, con límite de memoria y sin las claves de la app: un archivo dañado o malicioso no la tumba.
- El trabajo va por turnos y guarda página a página. Un manual largo no bloquea a los demás, y un reinicio no pierde lo leído.
- Los cinco manuales de ejemplo del proyecto original (1,661 páginas, 34 con OCR) tardan unos 35 segundos con 2 CPU. Mientras tanto la app sigue en unos 150 MB.

Después un modelo de lenguaje, por OpenRouter, arma el índice: secciones con título, páginas y un resumen de una frase. Si el PDF ya trae marcadores, el modelo solo los resume. Se hace una vez por manual y es lo que usará el asistente para decidir qué páginas leer. Sin `OPENROUTER_API_KEY` los manuales se leen igual, pero sin índice.

Si alguien sube un PDF idéntico a uno ya procesado, se reutiliza esa lectura sin gastar nada.

En local el OCR es opcional: `brew install tesseract tesseract-lang` o, en Debian y Ubuntu, `apt install tesseract-ocr tesseract-ocr-spa`. Sin él se lee solo el texto que ya trae el PDF.

## Correr todo con Docker

Con [Docker Desktop](https://www.docker.com/products/docker-desktop/) abierto:

```bash
docker compose up --build
```

La app queda en http://localhost:8000 y la documentación de la API en http://localhost:8000/api/docs. Se detiene con `Ctrl + C`; los datos se conservan.

Las fotos y los manuales se guardan en un servidor S3 local que arranca con lo demás. La primera vez se descargan los manuales de ejemplo, que aparecen en cuanto terminan.

## Desarrollo

Requiere [uv](https://docs.astral.sh/uv/) y Node 22.

```bash
docker compose up -d db storage
cp .env.example backend/.env

cd backend
uv sync
uv run alembic upgrade head
uv run python -m repara.seed                # máquinas de ejemplo
uv run uvicorn repara.main:app --reload    # terminal 1

cd frontend
npm install
npm run dev                                # terminal 2, http://localhost:5173
```

Tests (la base de tests se crea una sola vez):

```bash
docker compose exec db createdb -U repara repara_test
cd backend && uv run pytest
```

Nueva migración: `uv run alembic revision --autogenerate -m "descripcion"`.

## Desplegar en Railway

La infraestructura está en `.railway/railway.ts`: Postgres, bucket y web. Requiere la CLI de Railway 5.42.1 o posterior.

```bash
npm install --prefix .railway
railway login
railway init                # crea el proyecto y enlaza esta carpeta
railway config plan         # muestra los cambios sin aplicarlos
railway config apply
railway domain --service web
```

Para verificar emails hay que añadir `EMAILIT_API_KEY` a mano en las variables de `web`, con el dominio de `EMAIL_FROM` ya verificado en Emailit. Los enlaces e imágenes de los emails usan `PUBLIC_URL`, que por defecto es `https://repara.xavierjcruz.dev`.

Para el índice de los manuales se añade `OPENROUTER_API_KEY` de la misma forma, con un tope de gasto puesto en OpenRouter.

Railway necesita acceso al repositorio de GitHub. Después, cada push a `main` despliega solo.
