# SPDX-License-Identifier: AGPL-3.0-only
"""Original EnvShell-specific SVG resources, from simple geometric primitives."""
from pathlib import Path
import xml.etree.ElementTree as ET
LICENSE='<!-- SPDX-License-Identifier: AGPL-3.0-only; original EnvShell Rafruwu edition asset (2026). -->'
INK="#e7ecf1"
MUTED="#a0a9b6"
BLUE="#758bb0"
DIM="#6e7888"
def svg(body,width=24,height=24,view=None):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{view or f"0 0 {width} {height}"}">\n  {LICENSE}\n  {body}\n</svg>\n'
def stroke(body, color=INK, width=1.7):
    return f'<g fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</g>'
def path(d):return f'<path d="{d}"/>'
def line(x1,y1,x2,y2):return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'
def dot(x,y,r=1.15,color=INK):return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'
def rect(x,y,w,h,r=2,fill=None):return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"'+(f' fill="{fill}"' if fill else '')+'/>'
def status(kind,off=False,badge=False):
    c=MUTED if off else INK
    if kind=="wifi":
        g=stroke(path("M3.4 9.4 Q12 2.3 20.6 9.4 M6.2 12.7 Q12 8 17.8 12.7 M9.2 16 Q12 13.8 14.8 16"),c)+dot(12,19,1.25,c)
    elif kind=="bluetooth":
        g=stroke(path("M12 3.8 L17 8.5 L7 15.5 M7 8.5 L17 15.5 L12 20.2 Z"),c)
    elif kind=="dnd":
        g=stroke(path("M16.9 4.8 A8.3 8.3 0 1 0 19.2 17.5 A7.3 7.3 0 0 1 16.9 4.8 Z"),c)
    else:raise ValueError(kind)
    bg=rect(1,1,22,22,7,("#3b4454" if off else "#556780")) if badge else ""
    if off:g+=stroke(path("M4 20 L20 4"),c,1.9)
    return svg(bg+g)
def battery(level=75,charging=False):
    level=max(0,min(level,100))
    fill_width=round(15*level/100,2)
    body=stroke(rect(2.1,6.8,19,10.4,2.4)+line(22.7,10.25,22.7,13.75),INK,1.35)
    if fill_width:body+=rect(4,8.65,fill_width,6.7,1.1,BLUE if charging else INK)
    if charging:body+=f'<path fill="#202a37" stroke="#e7ecf1" stroke-width=".65" stroke-linejoin="round" d="M12.3 7.5l-3 5.2h2.4l-.4 3.5 3.6-5.1h-2.5z"/>'
    return svg(body)
def volume(level=3):
    g=stroke(path("M3.5 9 H7.5 L12.3 5.1 V18.9 L7.5 15 H3.5 Z"),INK,1.6)
    if level==0:g+=stroke(path("M15.6 9.8 L20.3 14.2 M20.3 9.8 L15.6 14.2"),MUTED,1.6)
    if level>=1:g+=stroke(path("M15.1 9.3 Q18 12 15.1 14.7"),INK,1.5)
    if level>=2:g+=stroke(path("M17.6 6.9 Q23 12 17.6 17.1"),INK,1.5)
    if level>=3:g+=stroke(path("M20 4.6 Q27 12 20 19.4"),INK,1.4)
    # Extend view box so high-volume outer arc cannot be clipped.
    return svg(g,24,24,"0 0 27 24")
def mark():
    return svg('<rect x="2" y="2" width="20" height="20" rx="7" fill="#263342" stroke="#788ba7" stroke-width="1"/>'
               '<path d="M6.5 8.4h7l3.4 3.3-3.4 3.7h-7l3.5-3.7Z" fill="#dbe6f4"/>'
               '<path d="M13.8 6.4h3.3l3.1 3.1-1.8 1.8Z" fill="#8daac9"/>'
               '<circle cx="17.4" cy="17.2" r="1.25" fill="#8daac9"/>')
def workstation():
    return svg('''<defs><linearGradient id="frame" x1="0" y1="0" x2="1" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="#34465d"/><stop offset="1" stop-color="#15202c"/></linearGradient><linearGradient id="screen" x1="0" y1="0" x2="1" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="#263e59"/><stop offset="1" stop-color="#192633"/></linearGradient></defs>
  <rect x="31" y="15" width="158" height="94" rx="11" fill="url(#frame)" stroke="#9aabc3" stroke-opacity=".72" stroke-width="1.5"/>
  <rect x="38" y="22" width="144" height="79" rx="5" fill="url(#screen)"/>
  <path d="M39 70 87 28h49L69 100H43q-5 0-5-5Z" fill="#7696bf" fill-opacity=".18"/>
  <rect x="48" y="32" width="124" height="4" rx="2" fill="#c2d2e4" fill-opacity=".28"/>
  <rect x="49" y="43" width="49" height="48" rx="5" fill="#0e1824" fill-opacity=".76" stroke="#a2b6cd" stroke-opacity=".3"/>
  <rect x="105" y="43" width="66" height="19" rx="5" fill="#758bb0" fill-opacity=".38" stroke="#a2b6cd" stroke-opacity=".3"/>
  <rect x="105" y="68" width="66" height="23" rx="5" fill="#0e1824" fill-opacity=".55" stroke="#a2b6cd" stroke-opacity=".3"/>
  <path d="M96 110h28l3 13h-34Z" fill="#64758d"/>
  <rect x="80" y="123" width="60" height="5" rx="2.5" fill="#8192a9"/>
  <circle cx="110" cy="105" r="1.3" fill="#d6e2eb"/>
''',220,140)
def resources():
    d={}
    for kind in ("wifi","bluetooth"):
        for off in (False,True):
            for clear in (False,True):
                n=kind+("-off" if off else "")+("-clear" if clear else "")+".svg"
                d[n]=status(kind,off,not clear)
    d["dnd.svg"]=status("dnd",badge=True)
    d["dnd-off.svg"]=status("dnd",off=True,badge=True)
    d["search.svg"]=svg(stroke('<circle cx="10.4" cy="10.4" r="5.8"/>'+line(14.7,14.7,20,20)))
    d["control-center.svg"]=svg(stroke(line(4,6,20,6)+line(4,12,20,12)+line(4,18,20,18),INK,1.5)+dot(8,6,2.2,BLUE)+dot(15,12,2.2,INK)+dot(10,18,2.2,BLUE))
    d["indicator.svg"]=svg(dot(3,3,2,INK),6,6)
    d["battery.svg"]=battery(75)
    d["battery-old.svg"]=battery(75)
    d["charging-battery.svg"]=battery(70,True)
    for n in range(0,101,10):
        d[f"battery/battery-{n:03d}.svg"]=battery(n)
        d[f"battery/battery-{n:03d}-charging.svg"]=battery(n,True)
    d["battery/battery-empty.svg"]=battery(0)
    d["battery/battery-full.svg"]=battery(100)
    d["audio-volume.svg"]=volume(3)
    for n in range(4):d[f"volume/audio-volume-{n}.svg"]=volume(n)
    d["envshell-mark.svg"]=mark()
    d["envshell-workstation.svg"]=workstation()
    for n,v in d.items():ET.fromstring(v)
    return d

if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Verify deterministic SVG files without writing")
    args=parser.parse_args()
    output=Path(__file__).resolve().parent/"svgs"
    for name,content in resources().items():
        path=output/name
        if args.check:
            if path.read_bytes()!=content.encode():raise SystemExit("Different SVG: "+name)
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(content.encode())
    print("47 original EnvShell SVG resources verified." if args.check else "47 original EnvShell SVG resources generated.")
