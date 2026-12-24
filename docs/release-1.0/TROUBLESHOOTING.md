# Solución de problemas

## Panel, Dock o launcher no aparecen

    systemctl --user status envshell-panel.service envshell-dock.service
    journalctl --user -u envshell-panel.service -b -n 60 --no-pager
    journalctl --user -u envshell-dock.service -b -n 60 --no-pager

Si la sesión está gestionada por systemd, no inicies panel.py/dock.py manualmente en paralelo. Reiniciá únicamente las unidades de EnvShell cuando sea necesario. Evitá pkill por nombres genéricos como Panel, Python o Dock.

## D-Bus o bandeja en conflicto

    busctl --user status org.envshell.Panel
    busctl --user status org.envshell.Launcher
    busctl --user status org.freedesktop.Notifications
    busctl --user status org.kde.StatusNotifierWatcher
    busctl --user get-property org.kde.StatusNotifierWatcher /StatusNotifierWatcher org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems

Si otro shell es propietario de notificaciones o bandeja, planificá su salida antes de intentar activar EnvShell. No detengas un PID no verificado. Algunos iconos solo admiten menú contextual, no la acción Activate. Steam y otras aplicaciones pueden registrar tray después de arrancar.

## Sin blur o escala extraña

    hyprctl configerrors
    hyprctl layers
    hyprctl getoption decoration:blur:enabled
    hyprctl getoption decoration:blur:size
    hyprctl getoption decoration:blur:passes

Comprobá namespace, reglas respectivas y la transparencia de GTK. No reduzcas globalmente la opacidad del texto ni apliques blur a la capa de captura de ratón. La plantilla Frost no debe sobrescribir tus reglas actuales.

## Super + Tab no funciona

    hyprctl plugin list
    hyprctl configerrors

EnvSpace depende de una revisión de Hymission compatible. Un cambio de Hyprland puede requerir reconstruir el plugin. No reinstales desde una fuente desconocida; revisá documentación del plugin y elegí una revisión compatible. Comprobá binds repetidos y que el plugin maneje el evento de soltar Super.

## Brillo, audio, grabación y luz nocturna

    ddcutil detect
    pactl info
    playerctl status

DDC/CI puede responder con DDCRC_VERIFY aun cuando el monitor cambió físicamente. Comprobá el dispositivo y el soporte del hardware; no fuerces valores repetidamente ni eleves el Panel a root. Para audio revisá la salida elegida en PipeWire/PulseAudio. Para vídeo y night light comprobá las herramientas opcionales mediante install.py --dependencies.

## EnvSettings o bloqueo fallan al ejecutar un script

Ejecutá desde envshell/ con el intérprete del proyecto:

    ../.venv/bin/python utils/envsettings.py
    ../.venv/bin/python -I utils/session_actions.py --help

El segundo comando comprueba el punto de entrada sin bloquear ni suspender. Si importaciones GI o Cvc fallan, revisá el venv y typelibs. No cambies PAM para arreglar un error de importación. La shell usa el mecanismo de bloqueo del sistema.

## Medición y privacidad

systemctl --user status y journalctl son diagnósticos locales. Al compartir salidas, ocultá nombres de usuario, rutas personales, identificadores, nombres de ventanas y credenciales. No compartas el contenido de preferencias, historial del portapapeles o benchmarks sin revisarlos.

PSS distribuye memoria compartida entre procesos; RSS no lo hace. El consumo de cgroup incluye auxiliares/caché; no sumes PSS al cgroup. Los porcentajes de CPU de la auditoría corresponden a un núcleo. La GPU medida globalmente no representa solo EnvShell.
