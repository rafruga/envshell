# EnvShell: instalación e integración

EnvShell usa los servicios de usuario Panel y Dock, no el watcher legado.
El instalador no toca configuraciones de terceros ni inicia servicios junto a otro shell.

## Preparación

- CachyOS / Hyprland con API Lua (revisión de referencia 0.57.2), UWSM y systemd de usuario.
- Python 3.12 y dependencias de Fabric GTK3 del repositorio. No instalar el paquete homónimo
  Fabric de PyPI. El instalador no descarga plugins ni decide sus revisiones.
- Hymission compatible con la compilación de Hyprland; revisar hyprpm list y hyprctl plugin list.
- Ejecutar python install.py --dependencies para comprobar herramientas y módulos.

## Reinstalación

Sobre una copia del commit base exacto, usar el instalador externo:
    python envshell-installer-v1.0.py --apply --source-zip /ruta/envshell-source-consolidated-v1.0.zip
En un checkout posterior que ya contiene EnvShell depurado, no se necesita el ZIP.
Para crear el entorno Python desde cero, revisar el requirements del proyecto y usar:
    python install.py --prepare-venv --requirements /ruta/requirements.cachyos.txt
No reemplaza ningún entorno existente.

Para generar el ZIP actualizado del código (sin configuración personal) antes de commitear:
    python install.py --export

    python install.py --setup-user
    python install.py --activate

El primer comando crea solo los servicios de usuario EnvShell que falten. El segundo
comprueba el entorno gráfico, dependencias y propietarios de D-Bus antes de habilitar
Panel y Dock. No detiene Noctalia ni otros servicios; resolver conflictos antes
de activar EnvShell. Los servicios de terceros hypridle y hyprpolkitagent quedan bajo
control del usuario.

## Hyprland, bloqueo y greeter

envshell-hyprland.lua.example reúne atajos y Frost como referencia para incorporar
a la configuración Lua existente. No se carga automáticamente: evitá teclas y reglas
duplicadas. UWSM debe exportar las variables Wayland y Hyprland al gestor de servicios.

Para el bloqueo por inactividad configurar hypridle con lock_cmd apuntando al
intérprete del proyecto y utils/session_actions.py lock. El lockscreen utiliza la
plantilla utils/envshell-hyprlock.conf y el fondo configurado localmente.
EnvGreeter nativo depende de greetd y configuración privilegiada: se conserva
la instalación existente y se deja su reinstalación para una etapa separada.
No se modifica PAM, greetd, sudo, monitores ni el arranque.

DDC/CI, MangoHud, captura de vídeo y luz nocturna requieren herramientas y hardware
compatibles. No se habilitan automáticamente.
