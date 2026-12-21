# Contribuir

Se aceptan mejoras a la interfaz y pruebas. Abre issues o pull requests sin información personal ni credenciales. Documenta la distribución, la versión de rclone y los pasos para reproducir.

## Pruebas de la interfaz

Con GTK 3, PyGObject y Xvfb instalados, ejecuta desde la raíz del repositorio:

```sh
(
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  xvfb-run -a /usr/bin/python3 -m unittest discover -s tests -v
)
```

Las pruebas de GTK y del instalador simulan sus dependencias. La prueba de creación del remoto usa rclone con credenciales ficticias y una configuración temporal. El montaje real, el consentimiento de Google y los cambios en archivos de Drive requieren pruebas adicionales.
