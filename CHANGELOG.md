# Historial

## 0.4.0-13

- Mantiene la guía visible mientras se configura la cuenta, añade los campos y acciones que faltaban, y muestra el estado real de OAuth.
- Cambia la pregunta de tipo de unidad por opciones en español.

## 0.4.0-12

- Mueve el botón Guía visual a Cuentas, junto a Conectar una cuenta.

## 0.4.0-11

- Numera las acciones en todas las pantallas de la guía y en los manuales.

## 0.4.0-10

- El primer paso de la guía usa las etiquetas de la pantalla de Google Cloud.

## 0.4.0-9

- Deja un único acceso a Guía visual en Inicio y conserva el retorno al paso desde Cuentas y Montaje.

## 0.4.0-8

- La guía empieza en el cliente Personal y se puede retomar desde Cuentas o Montaje.

## 0.4.0-7

- Destaca el botón Guía visual junto al encabezado de configuración en Inicio.

## 0.4.0-6

- Guía en la ventana principal con accesos directos a Cuentas, Google Cloud, el selector JSON y Montaje.
- Las ilustraciones distinguen los ejemplos de los botones de la aplicación.

## 0.4.0-5

- Guía visual integrada con ejemplos ficticios, desde instalar el paquete hasta verificar el montaje al iniciar sesión.

## 0.4.0-4

- Separa OAuth y sus procesos de la interfaz GTK. Las consultas de rclone se ejecutan en segundo plano.
- Respeta el modo de apertura del navegador y pide confirmación antes de cambiar una unidad compartida existente.
- Detecta las rutas de rclone, su configuración y FUSE. El diagnóstico muestra estados sin volcar el diario.
- Permite confirmar la desactivación en una terminal cuando Zenity no está disponible.

## 0.4.0-3

- Desactivar un montaje quita su marcador automático de Nautilus y conserva otros marcadores, credenciales y caché.

## 0.4.0-2

- Inicio ofrece configurar Google Drive cuando no hay conexiones guardadas.
- El asistente abre Google Drive API en el proyecto importado y lleva a Montaje cuando verifica el acceso.
- El paquete incluye el manual de instalación y primera conexión.

## 0.4.0

- La aplicación se presenta como GDrive Linux y recupera el logotipo original.
- El asistente guía la conexión en modo Personal e importa el JSON de un cliente OAuth de escritorio.
- Montaje agrupa la cuenta, sus rutas y el estado. Ajustes agrupa la apariencia y la búsqueda de versiones.
- Las credenciales se entregan a rclone por un canal local autenticado.
- La interfaz confirma el acceso después de comprobar el código de salida de rclone.
- El paquete conserva su identificador para actualizar instalaciones existentes.

## 0.2-beta
- Formulario GTK3 para crear un remoto Google Drive con credenciales OAuth propias.
- Autorización rclone desde la interfaz con enlace al navegador y respuestas interactivas.
- Selector de remotos, comprobación de acceso, instalación del montaje y estado systemd.
- Se elimina la dependencia de una terminal externa para el flujo normal de configuración.
- Pendiente: pruebas end-to-end y revisión de seguridad de la gestión de secretos.


## 0.2.3 Beta
- Detecta preguntas de rclone sin salto de línea y muestra diálogo en primer plano.
- Responde automáticamente a «Use auto config?» en sesiones gráficas.
- Abre enlaces de autorización detectados en navegador.
- Permite cancelar autorización y reintentar conexiones existentes sin sobrescribir credenciales.
- Oculta enlaces OAuth en el registro visible.
- Pendiente de validar en Ubuntu 26.04 y con diferentes versiones de rclone.
