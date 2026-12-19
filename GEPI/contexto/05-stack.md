# Stack tecnológico

## Por servicio

| Servicio | Tecnologías | Por qué |
|---|---|---|
| Automatización e IA | n8n (self-hosted), WhatsApp, IA con RAG (por ejemplo Gemini + ChromaDB) | Las automatizaciones corren en el servidor del cliente, sin pagar por ejecución a una plataforma externa. |
| Integraciones y datos | Python, FastAPI (APIs asíncronas), VPS / AWS | Conecta Mercado Pago, bancos, ARCA, tiendas online y Tango/Bejerman sin cambiar el sistema contable. |
| Programas de escritorio | Rust, Tauri, SQLite | Programas ultralivianos que funcionan sin internet y en computadoras modestas. |
| Sistemas a medida y web | React, TypeScript, Node.js, Prisma, PostgreSQL | Portales web tipados; una sola base para web y celular (app instalable sin tiendas). |

## Herramientas generales del equipo

- **Lenguajes:** Rust, TypeScript, JavaScript, Python.
- **Frontend:** React, Tailwind CSS, Chart.js.
- **Backend:** Node.js, Express, FastAPI.
- **Bases de datos:** PostgreSQL, MySQL, SQLite, Prisma (ORM), ChromaDB (vectorial).
- **Infraestructura:** Docker, servidores propios (VPS), AWS, cloud.
- **Automatización:** n8n self-hosted, integraciones B2B.
- **IA:** RAG con Gemini y ChromaDB.
- **Datos externos usados en proyectos:** NASA POWER (clima histórico), modelos FAO (agronomía).

## Stack de la landing oficial

- React 19 + TypeScript.
- Vite 7, con tres páginas (landing, /proceso, /proyectos) y sin router.
- Tailwind CSS 4.
- Escena 3D y animaciones propias en JavaScript (la G del logo en 3D en el inicio).
