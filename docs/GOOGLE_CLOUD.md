# Google Cloud OAuth

1. Crear un proyecto propio en Google Cloud.
2. Habilitar Google Drive API.
3. Configurar pantalla de consentimiento OAuth y agregar usuario de prueba si corresponde.
4. Crear credenciales OAuth de tipo aplicación de escritorio.
5. Configurar `rclone config` con el client ID y client secret **en el equipo local**, nunca en GitHub.
6. Autorizar mediante navegador.
7. Verificar con `rclone lsf NombreRemoto:`.

**Pendiente:** comprobar la posible caducidad de siete días en modo Prueba y las condiciones para pasar a Producción.
