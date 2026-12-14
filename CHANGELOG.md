# Historial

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
