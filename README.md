# LUDAFA Cobranzas

Plataforma responsive y preparada como PWA para vendedores y Cobranzas. El vendedor trabaja desde teléfono, tableta o computadora; Cobranzas dispone de sus bandejas de revisión y cierres de caja.

## Componentes

- `frontend/`: React + TypeScript + Tailwind CSS. Interfaz adaptativa, formularios de cobro y cierre de caja.
- `backend/`: FastAPI y Python. Reglas de pago, auditoría, alertas, modelo PostgreSQL/Supabase y cliente de lectura para Contifico.

## Iniciar el proyecto

### API

1. Copiar `backend/.env.example` a `backend/.env` y definir el `DATABASE_URL` de Supabase PostgreSQL.
2. Crear entorno virtual e instalar `backend/requirements.txt`.
3. Ejecutar desde `backend`: `uvicorn app.main:app --reload`.

La documentación queda disponible en `http://localhost:8000/docs`.

### Web

1. Desde `frontend`, instalar dependencias con `npm install`.
2. Ejecutar `npm run dev`.

## Seguridad y producción

Faltan por conectar: Supabase Auth para roles, Supabase Storage privado para comprobantes, OCR para extracción automática de banco y número, Alembic para migraciones, credenciales de Contifico y el endpoint/mapeo real de la API de sincronización.

## Reglas de negocio incluidas

- Las facturas se copian localmente desde Contifico: esta app no escribe en Contifico.
- Solo se registra cobro contra factura pendiente y nunca por un monto mayor al saldo.
- Todo cobro inicia como `PENDIENTE_REVISION`; Cobranzas puede aprobar, rechazar o pedir corrección, siempre con comentario.
- Un cierre de caja inferior al total reportado debe incluir una observación.
- Una factura anulada con pagos aprobados deja los pagos en `REASIGNACION_REQUERIDA` y genera una alerta.
- Las acciones relevantes se registran en `audit_logs`.
## Despliegue gratuito

### 1. Frontend: Vercel

Crear un proyecto desde este repositorio usando el directorio raíz `frontend`. Vercel detectará Vite. Configurar `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` y `VITE_API_URL` (la URL pública de Render). No configurar la cadena PostgreSQL, la clave de Contifico ni `CRON_SECRET` en Vercel.

### 2. Backend: Render

Crear un Blueprint desde el repositorio: Render leerá `render.yaml`. Configurar los valores secretos que Render solicita: `DATABASE_URL`, `CONTIFICO_API_KEY`, `CORS_ORIGINS` (la URL de Vercel) y `CRON_SECRET` (un valor aleatorio de al menos 16 caracteres). Render queda con `ENABLE_INTERNAL_SCHEDULER=false` porque GitHub Actions dispara la tarea.

### 3. Sincronización: GitHub Actions

Agregar en el repositorio los secretos `BACKEND_SYNC_URL` (por ejemplo, `https://tu-api.onrender.com`) y `CRON_SECRET` (el mismo valor configurado en Render). El flujo `.github/workflows/sync-contifico.yml` invoca la sincronización a las 08:00, 11:00, 13:00, 15:00 y 17:00 de Ecuador (UTC-5).

GitHub Actions y Render gratuitos pueden tener retrasos de inicio; el flujo reintenta la llamada y espera hasta cinco minutos para cubrir el inicio en frío de Render.
