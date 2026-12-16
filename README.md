# jonandoni.com en Vercel

La web se fabrica sola a partir de la lista `data/publications.json`.
Cada vez que cambia algo, Vercel la publica en 1-2 minutos.

## Qué hace sola
- **Días 1 y 15**: actualiza las citas de Scholar, busca novedades en ORCID, revisa errores y te manda un **resumen** (siempre, aunque no haya novedades).
- **Cada novedad o error** te llega por correo como **ficha con botones**. Pulsas uno, adjuntas el PDF si lo tienes y envías.
- **Cada 10 minutos** lee tus respuestas, publica y te confirma por correo.
- **Cada lunes**: busca apariciones tuyas en medios (Google News, Bing News, GDELT, pódcast, The Conversation, SINC y Bluesky) y te manda una **ficha por cada una nueva** (marcada «dudosa» si no está claro que seas tú). Al pulsar «Publicar», entra en la sección Medios y se actualizan los contadores y la tarjeta de la página principal. Lo que el filtro descarta va plegado en el resumen semanal.
- Si algo falla, te avisa por correo.

## Carpetas (por si curioseas)
- `data/publications.json`: tus publicaciones (la lista única).
- `data/medios.json`: tus apariciones en medios (la lista única de la sección Medios).
- `src/pages/`: el contenido de cada página. `src/site.css`: el diseño.
- `public/`: la web ya fabricada (no se toca a mano).
- `api/contacto.js`: el formulario de contacto.
