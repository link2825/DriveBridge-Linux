# Contribuir

Se aceptan mejoras a la GUI, pruebas y soluciones al problema de caducidad OAuth. Abrir issues o pull requests sin información personal ni credenciales. Documentar distribución, versión de rclone y pasos para reproducir.

## Pruebas de la interfaz

Con GTK 3, PyGObject y Xvfb instalados, ejecuta desde la raíz del repositorio:

```sh
(
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  xvfb-run -a /usr/bin/python3 -m unittest discover -s tests -v
)
```

Las pruebas simulan los procesos externos y guardan las preferencias en un directorio temporal. El montaje real, OAuth y los cambios en archivos de Google Drive requieren pruebas de integración por separado.
