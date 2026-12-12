# 📺 IPTV Comunitaria

### Canales abiertos, organizados y revisados por la comunidad

Explora las listas IPTV del proyecto, consulta el estado de los enlaces en el panel y ayuda a mejorar las fuentes compartiendo canales que tengas derecho a distribuir.

<p align="center">
  <a href="https://finnexusgroup-cyber.github.io/IPTV/"><strong>🌐 Abrir panel de control</strong></a>
  &nbsp; · &nbsp;
  <a href="https://github.com/finnexusgroup-cyber/IPTV/issues/new?template=aporte-canal.yml"><strong>🤝 Recomendar un canal o una fuente</strong></a>
</p>

---

## 🗂️ Listas disponibles

| Lista | Contenido | Archivo |
|---|---|---|
| 🇨🇴 **Colombia** | Canales de Colombia | [`colombia.m3u`](docs/colombia.m3u) |
| 🌎 **TV en Español** | Canales en español | [`tv-en-espanol.m3u`](docs/tv-en-espanol.m3u) |
| 🇫🇷 **TV en Francés** | Canales en francés | [`tv-en-frances.m3u`](docs/tv-en-frances.m3u) |
| 🎬 **Películas** | Películas y streams de video | [`peliculas.m3u`](docs/peliculas.m3u) |

Las listas limpias se generan a partir de las fuentes de `Fuentes/` y se actualizan automáticamente. El panel muestra los canales activos, los enlaces caídos y las estadísticas de cada lista.

## 💛 ¿Quieres aportar?

Pulsa **Recomendar un canal o una fuente** y completa el formulario. Elige la lista y el tipo de aporte:

- **Lista fuente:** comparte una URL pública M3U, M3U8 o W3U; se guardará como fuente de la lista elegida.
- **Canal o película individual:** comparte el nombre y la URL; se preparará una entrada M3U con categoría y logo opcional.

El sistema prepara un *pull request* con el formato y destino correctos, en un archivo individual dentro de la carpeta de la lista. Así cada sugerencia queda aislada y no pisa otros aportes. **Nada se agrega automáticamente:** revisaremos la propuesta antes de integrarla. Al aprobarla, el actualizador comprobará los enlaces y regenerará las listas.

### ✅ Antes de enviar

- Comparte únicamente enlaces públicos y estables que tengas autorización para distribuir.
- No incluyas cuentas, contraseñas, datos personales ni enlaces privados.
- Comprueba que la URL corresponde a la lista, canal o película que indicas.
- Si envías un canal o película individual, añade el nombre; la categoría y el logo son opcionales.

## 🔄 Cómo funciona

**Recomendación → revisión → pull request → actualización automática**

Cada enlace se verifica antes de aparecer en la lista limpia. Los enlaces duplicados se descartan.

---

<p align="center">
  Hecho con 📡 y 🤝 por la comunidad · <a href="https://github.com/finnexusgroup-cyber/IPTV">Ver el repositorio en GitHub</a>
</p>
