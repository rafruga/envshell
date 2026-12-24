"""Small validated Hyprland 0.57+ Lua dispatch helpers."""
import re
import subprocess
import threading
from loguru import logger

ADDRESS=re.compile(r"0x[0-9a-fA-F]+\Z")

def command(action,target):
    if action=="workspace":
        if type(target) is not int or not 1<=target<=2147483647:
            raise ValueError("Escritorio inválido")
        return f'hl.dispatch(hl.dsp.focus({{ workspace = "{target}" }}))'
    if not isinstance(target,str) or not ADDRESS.fullmatch(target):
        raise ValueError("Ventana inválida")
    if action=="focuswindow":
        return f'hl.dispatch(hl.dsp.focus({{ window = "address:{target}" }}))'
    if action=="closewindow":
        return f'hl.dispatch(hl.dsp.window.close({{ window = "address:{target}" }}))'
    raise ValueError("Acción inválida")

def dispatch(action,target):
    try:
        result=subprocess.run(["hyprctl","eval",command(action,target)],capture_output=True,text=True,timeout=3,check=False)
        if result.returncode==0 and result.stdout.strip().lower()=="ok":
            return True
        logger.warning("[Window action] {} no se pudo completar",action)
    except (OSError,ValueError,subprocess.SubprocessError):
        logger.warning("[Window action] {} no se pudo completar",action)
    return False

def dispatch_async(action,target):
    try: command(action,target)
    except ValueError: return
    threading.Thread(target=dispatch,args=(action,target),daemon=True).start()
