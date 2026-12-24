# Instalación

## 1. Alcance y entorno de referencia

Esta guía presupone una sesión Hyprland con la API Lua y UWSM/systemd de usuario ya operativa. La referencia validada es CachyOS con Hyprland 0.57.2 y un entorno virtual Python 3.12. No instala Linux, ni reemplaza el gestor de login, PAM, el compositor o Noctalia por la fuerza.

Noctalia y otros proveedores de notificaciones/bandeja no deben competir con EnvShell durante la activación. Conservá una sesión funcional y acceso a una TTY. No borres el entorno anterior para realizar una prueba.

## 2. Obtener el código

Esta distribución es un árbol fuente completo, no un delta Git. Cloná el repositorio de la edición Rafruwu o extraé el ZIP fuente en una carpeta nueva. No es necesario descargar el upstream ni ejecutar parches históricos.

Desde la raíz de esa copia:

    cd envshell
    python3 install.py --check

No instales sobre tu copia operativa si ya tenés EnvShell configurado. Si probás la release en el mismo equipo, evitá activar una segunda instancia; las pruebas gráficas de instalación limpia se hacen preferentemente en una VM o sesión separada. El archivo de configuración compilado se genera al iniciar; no se distribuye.

## 3. Dependencias y Python

| Grupo | Qué necesita |
| --- | --- |
| Base | Hyprland, UWSM, systemd, D-Bus, GTK3, PyGObject, GTK layer shell, Cvc, GdkPixbuf, Cairo |
| Python | Fabric de Fabric-Development (no el homónimo de PyPI), styledwidgets, hyprpy, loguru, setproctitle, toml, psutil, PyOpenGL |
| Audio y sesión | playerctl, pactl, notify-send, hyprlock; hyprshutdown para energía/salida |
| Portapapeles y capturas | wl-copy, wl-paste, cliphist, grim, slurp, awww |
| Vista de ventanas | Hymission compatible con la versión exacta de Hyprland |
| Opcionales | DDC/CI con ddcutil o brightnessctl, nmcli/NetworkManager, bluetoothctl/BlueZ, wf-recorder, ffprobe, wlr-randr, hyprsunset, MangoHud, hypridle, hyprpolkitagent |

La disponibilidad y los nombres de los paquetes dependen de la instalación y la versión de CachyOS. No hagas actualizaciones parciales con pacman. Confirmá qué paquetes faltan antes de instalarlos; evitá ejecutar scripts de instalación desconocidos.

Desde envshell/:

    ../.venv/bin/python install.py --dependencies

Si no existe el venv, revisá [requirements.cachyos.txt](../../requirements.cachyos.txt): fija las revisiones de Fabric y StyledWidgets y las versiones Python de referencia. No es un lockfile transitivo ni una garantía de instalación limpia. El requirements original del upstream no garantiza por sí solo compatibilidad con esta adaptación.

    python3 install.py --prepare-venv --requirements ../requirements.cachyos.txt

Usá el archivo de requisitos realmente disponible y revisado (o ajustá esa ruta). Este modo usa uv para preparar Python 3.12 e instalar los requisitos que le indiques; no sustituye un venv existente. Si la carpeta de Python ya existe, usá el entorno que funciona. Podés indicar un intérprete alternativo con --python.

    ../.venv/bin/python install.py --dependencies

## 4. Integración en Hyprland

Revisá [la plantilla Lua de ejemplo](../../envshell/integration/envshell-hyprland.lua.example) y trasladá únicamente los bloques necesarios a tu configuración. Resolvé teclas y reglas duplicadas; conservá tu configuración de monitores, colores y el valor de mainMod. Las reglas Frost son un punto de partida, no un requisito.

Comprobá que Hymission esté disponible, y que el compilado corresponda a tu Hyprland. La actualización automática de plugins no forma parte de este instalador.

    hyprctl plugin list
    hyprctl configerrors

No se debe desenfocar una superficie de captura de ratón que cubre toda la pantalla. Evitá una regla genérica de blur para todas las capas.

## 5. Servicios del usuario

Solo para una instalación nueva:

    ../.venv/bin/python install.py --setup-user
    ../.venv/bin/python install.py --activate

El primer comando crea las unidades de Panel y Dock que falten; no sobrescribe unidades distintas. El segundo comprueba dependencias, entorno de sesión y ciertos propietarios de D-Bus antes de habilitarlas. No detiene otros shells. Si existe un conflicto, resolvelo manualmente antes de continuar. No ejecutes un watcher legado en paralelo.

    systemctl --user status envshell-panel.service envshell-dock.service
    busctl --user list

El instalador **no** instala ni habilita hypridle ni hyprpolkitagent; se gestionan por separado. El bloqueo de inactividad y sus tiempos se configuran en hypridle. Para la acción de bloqueo apuntá al Python del proyecto y al script utils/session_actions.py lock. Verificá el bloqueo en una sesión real antes de activar suspensión automática.

## 6. Reanudación, desactivación y recuperación

Para recargar código ya instalado:

    systemctl --user restart envshell-panel.service envshell-dock.service

Para desactivar la shell de esta sesión y su inicio automático, solo cuando hayas preparado otro medio de uso del escritorio:

    systemctl --user disable --now envshell-panel.service envshell-dock.service

Esto no elimina tus preferencias, archivos fuente ni unidades. No borres paquetes ni cambies greetd desde esta guía. La recuperación de un greeter no funcional depende del sistema y debe planificarse por separado.

El instalador público no contiene la recuperación de parches históricos. Para volver a la versión anterior, conservá el código y las unidades de servicio anteriores; no sobrescribas ni borres tu instalación operativa.

## 7. EnvGreeter y publicación

EnvGreeter Native se desarrolló aparte sobre ReGreet 0.5.0. No forma parte del ZIP de shell, ni este instalador modifica /etc/greetd, PAM, las credenciales o los temas del login. La revisión de distribución y sus licencias está en [THIRD-PARTY.md](THIRD-PARTY.md).
