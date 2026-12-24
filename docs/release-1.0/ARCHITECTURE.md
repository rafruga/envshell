# Arquitectura

EnvShell conserva la base Python/Fabric GTK3 del proyecto original y separa la gestión de sesión, presentación y servicios. El objetivo es reducir duplicación, evitar bloqueos en la interfaz y mantener las preferencias fuera del código.

## Procesos y responsabilidades

| Entrada o módulo | Responsabilidad |
| --- | --- |
| envshell/panel.py | Panel, notch, control center, EnvLight, notificaciones, IPC |
| envshell/dock.py | Dock elegido por configuración (conserva ambos modos) |
| envshell/utils/shell_runtime.py | Inicialización de logs, CSS y monitor de estilos |
| envshell/utils/panel_ipc.py | API D-Bus y distribución de acciones de teclado |
| envshell/modules/envlight/envspace.py | Puente al plugin Hymission, sin renderer de miniaturas propio |
| envshell/modules/envlight/clipboard_history.py | Historial temporal, inicio/pausa/cierre |
| envshell/modules/envnoti/notification_store.py | Implementación de notificaciones |
| envshell/widgets/panel_extras.py | Bandeja y menús auxiliares |
| envshell/utils/settings_store.py, appearance_store.py, personalization_store.py | Validación, lectura y persistencia de preferencias |
| envshell/utils/atomic_io.py | Escrituras atómicas compartidas |
| envshell/utils/appearance_runtime.py, appearance_css.py | Aplicación dinámica de apariencia |
| envshell/utils/desktop_capture.py, screenshots.py, envdisplay.py, desktop_night.py | Capturas, grabación y adaptadores de pantalla |
| envshell/utils/envgame_core.py, envgame_bus.py, envgame_performance.py | Política del modo juego, IPC, perfiles/CSV de MangoHud |
| envshell/utils/app_scope.py | Aislamiento del lanzamiento de aplicaciones |
| envshell/utils/session_actions.py | Acciones permitidas de bloqueo, suspensión y sesión |

## Límites de integración

- Hyprland controla ventanas y capas de Wayland; EnvShell solicita acciones mediante adaptadores y D-Bus. Hymission es código externo y renderiza el overview.
- Los dispositivos de audio, red y hardware se gestionan mediante los servicios y las herramientas del sistema.
- Los servicios user envshell-panel.service y envshell-dock.service sustituyen la supervisión del watcher para el uso de referencia. El watcher y main.py se conservan como compatibilidad upstream; no se ejecutan junto con ambos servicios.
- Las aplicaciones iniciadas en scopes independientes no deben desaparecer al reiniciar el Panel/Dock. Los procesos lanzados antes de esa integración pueden seguir asociados a un cgroup antiguo.

## Interfaces D-Bus

| Nombre de bus | Ruta | Rol |
| --- | --- | --- |
| org.envshell.Panel | /org/envshell/Panel | Acciones del shell |
| org.envshell.Launcher | /org/envshell/Launcher | Launcher |
| org.envshell.Game | /org/envshell/Game | Estado/política de juego |
| org.freedesktop.Notifications | /org/freedesktop/Notifications | Notificaciones |
| org.kde.StatusNotifierWatcher | /StatusNotifierWatcher | Registro de iconos de bandeja |

Consultá la introspección de la sesión con busctl --user introspect en lugar de adivinar métodos. EnvShell debe ser el único propietario de los servicios que implementa; no compete deliberadamente con otro daemon.

## Estilo y rendimiento

El material Frost combina CSS de superficies con blur de Hyprland en namespaces específicos. El blur es responsabilidad del compositor; el CSS aporta color, alpha, borde y contraste. Los efectos mantienen una separación entre superficies y capas transparentes de captura de ratón.

FrameGate mantiene el límite de trabajo de animación del Dock; la antigua pila de miniaturas 3D (window_switcher, deck_gl, window_carousel) se retiró. También se conservan mecanismos de caché acotada, actualización según visibilidad y manejo de auxiliares. Las mediciones de GPU global incluyen el compositor y otras apps.

## Desarrollo

Desde envshell/:

    ../.venv/bin/python -B -m unittest discover -s tests -v

La suite de diez casos es localizada, no equivale a una prueba integral de GTK/Wayland. Completala con pruebas reales de apertura/cierre, foco, arrastre, tray, OSD, cambios de pantalla, bloqueo, suspensión y logging de juegos.

Al cambiar Python, mantené las capas de persistencia puras cuando sea posible, no añadas polling global sin medir, evitá bloquear el hilo GTK con comandos externos y conservá compatibilidad de las interfaces IPC. Los cambios de licencia/atribución deben preservar los avisos previos.
