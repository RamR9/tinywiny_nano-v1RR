"""TinyWiny Abstract
Parametric microstructure generator with binary STL and exact .twbuild export.
STEP/STP export and CadQuery dependency are intentionally removed.
Units inside the model and .twbuild are micrometres; STL coordinates are mm.
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from datetime import datetime, timezone
import math, json, struct, os, hashlib

PI = math.pi
SCRIPT_DIR = Path(__file__).resolve().parent
APP_VERSION = "TinyWinyAbstract-3.0-cylinder-demo"
TWB_FORMAT = "TinyWinyBuild"
TWB_VERSION = 1
PILLAR_EMBED_DEPTH_UM = 1.0

root = tk.Tk()
root.title("TinyWiny Abstract - Microstructure Generator v3")
root.geometry("1120x850")
container = ttk.Frame(root)
container.pack(fill="both", expand=True)
sidebar = ttk.Frame(container, padding=10)
sidebar.pack(side="left", fill="y")
ttk.Label(sidebar, text="TinyWiny", font=("Arial", 16, "bold")).pack(pady=(5, 18))
workspace = ttk.Frame(container)
workspace.pack(side="left", fill="both", expand=True)
PAGES = {}
PAGE_NAMES = ["Substrate", "Bottom support / scaffold", "Side canal", "Micropillars", "Perimeter wall", "STL export", ".twbuild export", "Previews & calculation"]
for name in PAGE_NAMES:
    frame = ttk.Frame(workspace)
    canvas = tk.Canvas(frame, highlightthickness=0)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = ttk.Frame(canvas, padding=18)
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda e, c=canvas: c.configure(scrollregion=c.bbox("all")))
    canvas.bind("<Configure>", lambda e, c=canvas, w=win: c.itemconfigure(w, width=e.width))
    PAGES[name] = (frame, inner, canvas)

def show_page(name):
    for frame, _, _ in PAGES.values(): frame.pack_forget()
    PAGES[name][0].pack(fill="both", expand=True)
    for key, button in NAV_BUTTONS.items():
        button.state(["disabled"] if key == name else ["!disabled"])

NAV_BUTTONS = {}
for name in PAGE_NAMES:
    button = ttk.Button(sidebar, text=name, command=lambda n=name: show_page(n), width=27)
    button.pack(fill="x", pady=4)
    NAV_BUTTONS[name] = button
active_page = "Substrate"
def section(title):
    f = ttk.LabelFrame(PAGES[active_page][1], text=title, padding=12)
    f.pack(fill="x", pady=7)
    return f
show_page("Substrate")

def field(parent, label, default):
    row = ttk.Frame(parent); row.pack(fill="x", pady=3)
    ttk.Label(row, text=label).pack(side="left")
    e = ttk.Entry(row, width=22); e.insert(0, str(default)); e.pack(side="right", padx=6)
    return e

def info(parent, text):
    ttk.Label(parent, text=text, foreground="#526475", wraplength=680, justify="left").pack(anchor="w", pady=5)

def number(entry, name, positive=False):
    try: x = float(entry.get())
    except ValueError: raise ValueError(f"{name} must be numeric.")
    if not math.isfinite(x): raise ValueError(f"{name} must be finite.")
    if positive and x <= 0: raise ValueError(f"{name} must be greater than zero.")
    if not positive and x < 0: raise ValueError(f"{name} cannot be negative.")
    return x

def set_entry(entry, value):
    state = str(entry.cget("state")); entry.configure(state="normal")
    entry.delete(0, tk.END); entry.insert(0, str(value)); entry.configure(state=state)

def safe_path(raw, extensions):
    p = Path(raw.strip()).expanduser()
    if not p.name: raise ValueError("Select an export filename.")
    if p.suffix.lower() not in extensions: p = p.with_suffix(extensions[0])
    if not p.parent.is_dir(): raise ValueError("Export folder does not exist.")
    return p

# Header
ttk.Label(PAGES["Substrate"][1], text="TinyWiny Abstract", font=("Arial", 17, "bold")).pack(pady=(0, 3))
ttk.Label(PAGES["Substrate"][1], text="Exact parametric build representation + optional STL", foreground="#526475").pack(pady=(0, 12))

# 1 substrate
f = section("1. Main Substrate")
substrate_type = tk.StringVar(value="Solid disk")
ttk.Combobox(f, textvariable=substrate_type, values=["Solid disk", "Annular ring", "Spherical top disk", "Rectangular plate", "Square", "Hexagon", "Diamond"], state="readonly").pack(fill="x", pady=5)
outer_d = field(f, "Outer diameter (µm)", 5000)
inner_d = field(f, "Inner diameter (µm)", 2500)
base_h = field(f, "Base thickness (µm)", 420)
sphere_d = field(f, "Sphere diameter (µm)", 45000)
plate_l = field(f, "Plate length X (µm)", 5000)
plate_w = field(f, "Plate width Y (µm)", 3000)
diamond_angle = field(f, "Diamond acute angle (degrees; π/3 = 60°)", 60)
def update_substrate_fields(*_):
    kind = substrate_type.get()
    for e in (inner_d, sphere_d, plate_l, plate_w, diamond_angle): e.master.pack_forget()
    outer_d.master.pack_forget()
    if kind != "Rectangular plate": outer_d.master.pack(fill="x", pady=3, before=base_h.master)
    if kind == "Annular ring": inner_d.master.pack(fill="x", pady=3, before=base_h.master)
    elif kind == "Spherical top disk": sphere_d.master.pack(fill="x", pady=3, after=base_h.master)
    elif kind == "Rectangular plate":
        plate_l.master.pack(fill="x", pady=3, before=base_h.master); plate_w.master.pack(fill="x", pady=3, before=base_h.master)
    elif kind == "Diamond": diamond_angle.master.pack(fill="x", pady=3, after=outer_d.master)
substrate_type.trace_add("write", update_substrate_fields); update_substrate_fields()

active_page = 'Bottom support / scaffold'
# 2 support
f = section("2. Lower Support Disk")
support_on = tk.BooleanVar(value=False)
ttk.Checkbutton(f, text="Enable lower support disk", variable=support_on).pack(anchor="w")
support_d = field(f, "Outer diameter (µm)", 7000)
support_h = field(f, "Thickness (µm)", 500)
support_hole = field(f, "Center hole diameter (µm)", 0)
info(f, "Support top is Z = 0 and extends downward.")

active_page = 'Side canal'
# 3 extension
f = section("3. Side Canal / Positive Extension")
extension_on = tk.BooleanVar(value=False)
ttk.Checkbutton(f, text="Enable solid side extension", variable=extension_on).pack(anchor="w")
extension_w = field(f, "Width (µm)", 400)
extension_h = field(f, "Height (µm)", 300)
extension_l = field(f, "Outward length (µm)", 1000)

active_page = 'Micropillars'
# 4 pillars
pillar_frame = section("4. Micropillars")
pillars_on = tk.BooleanVar(value=True)
ttk.Checkbutton(pillar_frame, text="Enable micropillars", variable=pillars_on).pack(anchor="w")
pillar_type = tk.StringVar(value="Cylinder")
cylinder_frame = ttk.LabelFrame(pillar_frame, text="Cylindrical Dummy", padding=9)
cylinder_frame.pack(fill="x", pady=5)
pillar_d = field(cylinder_frame, "Diameter (µm)", 40)
cylinder_h = field(cylinder_frame, "Cylinder height (µm)", 80)
info(cylinder_frame, "Plain circular cylinder with a flat top.")

# array
array_frame=ttk.LabelFrame(pillar_frame,text="Array Distribution",padding=9); array_frame.pack(fill="x",pady=8)
grid_type=tk.StringVar(value="Square grid")
ttk.Combobox(array_frame,textvariable=grid_type,values=["Square grid","Hexagonal grid"],state="readonly").pack(fill="x",pady=4)
pitch_x=field(array_frame,"Pitch X (µm)",100)
auto_pitch_y=tk.BooleanVar(value=True); ttk.Checkbutton(array_frame,text="Automatic Y pitch",variable=auto_pitch_y).pack(anchor="w")
pitch_y=field(array_frame,"Pitch Y (µm)",100)
outer_clear=field(array_frame,"Outer edge clearance (µm)",50)
inner_clear=field(array_frame,"Inner edge clearance (µm)",50)

# New perimeter wall feature
active_page = "Perimeter wall"
wall_frame = section("5. Perimeter wall with left-side top canal")
wall_on = tk.BooleanVar(value=False)
ttk.Checkbutton(wall_frame, text="Enable perimeter wall", variable=wall_on).pack(anchor="w")
wall_height = field(wall_frame, "Wall height (µm)", 300)
wall_thickness = field(wall_frame, "Wall thickness (µm)", 300)
canal_width = field(wall_frame, "Canal width (µm)", 100)
canal_depth = field(wall_frame, "Canal depth from wall top (µm)", 100)
info(wall_frame, "Wall follows the outer substrate perimeter, extends upward from its top, and has a radial through-wall notch at the left (-X) side.")

active_page = 'STL export'
# 5 STL
stl_frame=section("5. STL Export Settings")
stl_quality=tk.StringVar(value="High")
ttk.Combobox(stl_frame,textvariable=stl_quality,values=["Draft","Medium","High","Very High","Ultra","Custom"],state="readonly").pack(fill="x",pady=4)
stl_chord=field(stl_frame,"Chord tolerance (µm)",0.25)
STL_PRESETS={"Draft":2.0,"Medium":0.5,"High":0.25,"Very High":0.1,"Ultra":0.05}
stl_quality.trace_add("write",lambda *_: set_entry(stl_chord,STL_PRESETS[stl_quality.get()]) if stl_quality.get() in STL_PRESETS else None)
stl_limit=field(stl_frame,"Maximum triangles",3000000)
stl_pillars=tk.BooleanVar(value=True); ttk.Checkbutton(stl_frame,text="Include micropillar array",variable=stl_pillars).pack(anchor="w")
stl_path=tk.StringVar(value=str(SCRIPT_DIR/"TinyWiny_Model.stl"))
def browse_stl():
    x=filedialog.asksaveasfilename(title="Save STL",initialdir=str(SCRIPT_DIR),defaultextension=".stl",filetypes=[("STL files","*.stl")])
    if x: stl_path.set(x)
r=ttk.Frame(stl_frame);r.pack(fill="x",pady=6);ttk.Entry(r,textvariable=stl_path).pack(side="left",fill="x",expand=True);ttk.Button(r,text="Browse",command=browse_stl).pack(side="right",padx=5)

active_page = '.twbuild export'
# 6 TWBUILD
twb_frame=section("6. Exact Build Representation (.twbuild)")
twb_path=tk.StringVar(value=str(SCRIPT_DIR/"TinyWiny_Model.twbuild"))
twb_expand_positions=tk.BooleanVar(value=True)
ttk.Checkbutton(twb_frame,text="Store resolved pillar positions",variable=twb_expand_positions).pack(anchor="w")
def browse_twb():
    x=filedialog.asksaveasfilename(title="Save TinyWiny build",initialdir=str(SCRIPT_DIR),defaultextension=".twbuild",filetypes=[("TinyWiny build","*.twbuild")])
    if x: twb_path.set(x)
r=ttk.Frame(twb_frame);r.pack(fill="x",pady=6);ttk.Entry(r,textvariable=twb_path).pack(side="left",fill="x",expand=True);ttk.Button(r,text="Browse",command=browse_twb).pack(side="right",padx=5)
info(twb_frame,"JSON-based exact pre-STL representation. It stores parametric substrate, support, extension, exact pillar profile, array recipe, resolved placement/orientation data, bounds and integrity hash. Units are µm.")

# Model
def wall_parameters(outer, rect, thick, sphere):
    if not wall_on.get(): return None
    h = number(wall_height, "Wall height", True)
    t = number(wall_thickness, "Wall thickness", True)
    w = number(canal_width, "Canal width", True)
    d = number(canal_depth, "Canal depth", True)
    if d > h: raise ValueError("Canal depth cannot exceed wall height.")
    if rect:
        if 2*t >= min(rect): raise ValueError("Wall thickness too large for rectangular substrate.")
        if w >= rect[1]-2*t: raise ValueError("Canal too wide for rectangular wall.")
    else:
        if t >= outer: raise ValueError("Wall thickness must be smaller than substrate radius.")
        if w >= 2*(outer-t): raise ValueError("Canal width is too large.")
    return {"height":h,"thickness":t,"canal_width":w,"canal_depth":d,"side":"left (-X)","reference":"substrate top"}

def polygon_outline(p):
    kind = p.get("shape")
    R = p["outer"]
    if kind == "Square": return [(-R,-R),(R,-R),(R,R),(-R,R)]
    if kind == "Hexagon": return [(R*math.cos(i*PI/3), R*math.sin(i*PI/3)) for i in range(6)]
    if kind == "Diamond":
        a = math.radians(p["diamond_angle"])/2
        return [(R*math.cos(a),0),(0,R*math.sin(a)),(-R*math.cos(a),0),(0,-R*math.sin(a))]
    if p["rect"]:
        x,y=p["rect"][0]/2,p["rect"][1]/2
        return [(-x,-y),(x,-y),(x,y),(-x,y)]
    return None

def inset_polygon(vertices, t):
    # Intersection of adjacent inward-offset lines: mitred, gap-free corners.
    lines=[]
    for a,b in zip(vertices,vertices[1:]+vertices[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1]; L=math.hypot(dx,dy)
        nx,ny=-dy/L,dx/L
        lines.append(((a[0]+t*nx,a[1]+t*ny),(dx,dy)))
    out=[]
    for i in range(len(vertices)):
        a,u=lines[i-1];b,v=lines[i]
        cross=lambda q,r:q[0]*r[1]-q[1]*r[0]
        den=cross(u,v)
        if abs(den)<1e-12: raise ValueError("Degenerate polygon wall")
        k=cross((b[0]-a[0],b[1]-a[1]),v)/den
        out.append((a[0]+k*u[0],a[1]+k*u[1]))
    return out

def polygon_triangles(poly,z0,z1):
    # Convex polygon fan: closed top, bottom and sides.
    center=(sum(x for x,y in poly)/len(poly),sum(y for x,y in poly)/len(poly))
    for a,b in zip(poly,poly[1:]+poly[:1]):
        yield (center[0],center[1],z1),(a[0],a[1],z1),(b[0],b[1],z1)
        yield (center[0],center[1],z0),(b[0],b[1],z0),(a[0],a[1],z0)
        yield from boxless_quad((a[0],a[1],z0),(b[0],b[1],z0),(b[0],b[1],z1),(a[0],a[1],z1))

def boxless_quad(a,b,c,d):
    yield a,b,c
    yield a,c,d

def wall_triangles(p,tol):
    wall=p["wall"]
    if wall is None:return
    h,t,w,d=(wall[k] for k in ("height","thickness","canal_width","canal_depth"))
    outer=polygon_outline(p)
    if outer is None:
        # Circular wall: shared segment boundaries and closed notch step faces.
        R=p["outer"]; r=R-t
        half=math.asin(min(.999999,w/(2*r)))
        n=max(96,circle_segments(R,tol))
        angles=sorted(set([2*PI*i/n for i in range(n+1)]+[PI-half,PI+half]))
        def v(radius,a,z):return (radius*math.cos(a),radius*math.sin(a),surface_height(radius,p)+z)
        for a,b in zip(angles,angles[1:]):
            cut=PI-half < (a+b)/2 < PI+half
            top=h-d if cut else h
            yield from boxless_quad(v(r,a,top),v(R,a,top),v(R,b,top),v(r,b,top))
            yield from boxless_quad(v(r,a,0),v(r,b,0),v(R,b,0),v(R,a,0))
            yield from boxless_quad(v(R,a,0),v(R,b,0),v(R,b,top),v(R,a,top))
            yield from boxless_quad(v(r,b,0),v(r,a,0),v(r,a,top),v(r,b,top))
        for a in (PI-half,PI+half):
            yield from boxless_quad(v(r,a,h-d),v(R,a,h-d),v(R,a,h),v(r,a,h))
        return
    inner=inset_polygon(outer,t)
    z=p["thick"]
    # Choose leftmost edge; split it at canal edges, preserving exact shared corner vertices.
    edge=min(range(len(outer)),key=lambda i:(outer[i][0]+outer[(i+1)%len(outer)][0])/2)
    for i in range(len(outer)):
        j=(i+1)%len(outer)
        a,b=outer[i],outer[j]; c,e=inner[i],inner[j]
        length=math.dist(a,b)
        if i==edge and w>=length:raise ValueError("Canal wider than selected wall edge")
        cuts=[0,.5-w/(2*length),.5+w/(2*length),1] if i==edge else [0,1]
        def lerp(q,r,f):return(q[0]*(1-f)+r[0]*f,q[1]*(1-f)+r[1]*f)
        def v(q,height):return(q[0],q[1],z+height)
        for k,(f0,f1) in enumerate(zip(cuts,cuts[1:])):
            a0,a1=lerp(a,b,f0),lerp(a,b,f1)
            b0,b1=lerp(c,e,f0),lerp(c,e,f1)
            top=h-d if i==edge and k==1 else h
            yield from boxless_quad(v(a0,0),v(a1,0),v(a1,top),v(a0,top))
            yield from boxless_quad(v(b1,0),v(b0,0),v(b0,top),v(b1,top))
            yield from boxless_quad(v(a0,top),v(a1,top),v(b1,top),v(b0,top))
            yield from boxless_quad(v(a1,0),v(a0,0),v(b0,0),v(b1,0))
        if i==edge:
            for f in cuts[1:3]:
                a0,b0=lerp(a,b,f),lerp(c,e,f)
                yield from boxless_quad(v(a0,h-d),v(b0,h-d),v(b0,h),v(a0,h))

def parameters():
    rect=substrate_type.get()=="Rectangular plate"
    lx=number(plate_l,"Plate length",True) if rect else None; ly=number(plate_w,"Plate width",True) if rect else None
    outer=max(lx,ly)/2 if rect else number(outer_d,"Main diameter",True)/2
    shape=substrate_type.get()
    angle=number(diamond_angle,"Diamond angle",True) if shape=="Diamond" else 60.0
    if shape=="Diamond" and not 1 < angle < 179:raise ValueError("Diamond angle must be between 1 and 179 degrees")
    thick=number(base_h,"Main thickness",True); inner=0.0; sphere=None
    if substrate_type.get()=="Annular ring":
        inner=number(inner_d,"Inner diameter",True)/2
        if inner>=outer: raise ValueError("Main inner diameter must be smaller than outer diameter.")
    if substrate_type.get()=="Spherical top disk":
        sphere=number(sphere_d,"Sphere diameter",True)/2
        if sphere<=outer: raise ValueError("Sphere radius must exceed disk radius.")
    support=None
    if support_on.get():
        od=number(support_d,"Support diameter",True); hole=number(support_hole,"Support hole"); h=number(support_h,"Support height",True)
        if hole>=od: raise ValueError("Support hole must be smaller than support diameter.")
        support={"outer":od/2,"inner":hole/2,"height":h}
    ext=None
    if extension_on.get(): ext={"w":number(extension_w,"Extension width",True),"h":number(extension_h,"Extension height",True),"length":number(extension_l,"Extension length",True)}
    result={"shape":shape,"diamond_angle":angle,"outer":outer,"rect":[lx,ly] if rect else None,"inner":inner,"thick":thick,"sphere":sphere,"support":support,"ext":ext,"wall":wall_parameters(outer, [lx,ly] if rect else None, thick, sphere)}
    if result["wall"] and polygon_outline(result):
        inset_polygon(polygon_outline(result),result["wall"]["thickness"])
        poly=polygon_outline(result)
        innerpoly=inset_polygon(poly,result["wall"]["thickness"])
        if any(sum((b[k]-a[k])**2 for k in (0,1))<1e-12 for a,b in zip(innerpoly,innerpoly[1:]+innerpoly[:1])):raise ValueError("Wall too thick for substrate")
        if any((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])<=0 for a,b,c in zip(innerpoly,innerpoly[1:]+innerpoly[:1],innerpoly[2:]+innerpoly[:2])):raise ValueError("Wall too thick for this polygon")
    return result
def surface_height(r,p):
    if p["sphere"] is None:return p["thick"]
    R=p["sphere"];return p["thick"]+math.sqrt(max(0,R*R-r*r))-math.sqrt(R*R-p["outer"]**2)
def surface_normal(x,y,p):
    if p["sphere"] is None:return (0.0,0.0,1.0)
    R=p["sphere"];return (x/R,y/R,math.sqrt(max(0,1-(x*x+y*y)/(R*R))))
def transform_vertex(v,x,y,zbase,p):
    u,vv,h=v; nx,ny,nz=surface_normal(x,y,p); k=1/(1+nz)
    return (x+(1-nx*nx*k)*u-nx*ny*k*vv+nx*h,y-nx*ny*k*u+(1-ny*ny*k)*vv+ny*h,zbase-nx*u-ny*vv+nz*h)
def extension_geometry(p):
    if not p["ext"]:return None
    e=p["ext"]; radius=p["support"]["outer"] if p["support"] else p["outer"]; z0=-p["support"]["height"] if p["support"] else 0; half=e["w"]/2
    x0=p["rect"][0]/2 if p["rect"] and not p["support"] else math.sqrt(max(0,radius**2-half**2))
    return {"x0":x0,"x1":x0+e["length"],"y0":-half,"y1":half,"z0":z0,"z1":z0+e["h"]}
def pillar_profile():
    radius = number(pillar_d, "Pillar diameter", True) / 2
    height = number(cylinder_h, "Cylinder height", True)
    return [(-PILLAR_EMBED_DEPTH_UM, radius), (0.0, radius), (height, radius)]
def array_recipe(p,profile):
    px=number(pitch_x,"Pitch X",True); py=px*math.sqrt(3)/2 if auto_pitch_y.get() and grid_type.get()=="Hexagonal grid" else px if auto_pitch_y.get() else number(pitch_y,"Pitch Y",True)
    return {"grid_type":grid_type.get(),"pitch_x":px,"pitch_y":py,"automatic_pitch_y":auto_pitch_y.get(),"outer_clearance":number(outer_clear,"Outer clearance"),"inner_clearance":number(inner_clear,"Inner clearance") if p["inner"] else 0.0,"pillar_envelope_radius":max(r for z,r in profile)}
def iter_positions(p,profile):
    if not pillars_on.get():return
    a=array_recipe(p,profile);px,py,radius,oc,ic=a["pitch_x"],a["pitch_y"],a["pillar_envelope_radius"],a["outer_clearance"],a["inner_clearance"]
    nearest=min(px,math.hypot(px/2,py)) if grid_type.get()=="Hexagonal grid" else min(px,py)
    if nearest<2*radius-1e-8:raise ValueError("Pillars overlap. Increase pitch.")
    if p["rect"]:
        hx=p["rect"][0]/2-oc-radius;hy=p["rect"][1]/2-oc-radius
        if hx<0 or hy<0:return
        ny=math.floor(hy/py)
        for j in range(-ny,ny+1):
            shift=px/2 if grid_type.get()=="Hexagonal grid" and j%2 else 0
            for i in range(math.ceil((-hx-shift-1e-8)/px),math.floor((hx-shift+1e-8)/px)+1):yield i*px+shift,j*py
        return
    poly=polygon_outline(p)
    if poly:
        # Offset boundary inward by pillar envelope and edge clearance.
        boundary=inset_polygon(poly,oc+radius)
        ymin=min(y for x,y in boundary);ymax=max(y for x,y in boundary)
        def inside(x,y):
            return all((b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0])>=-1e-7 for a,b in zip(boundary,boundary[1:]+boundary[:1]))
        for j in range(math.ceil(ymin/py),math.floor(ymax/py)+1):
            y=j*py;shift=px/2 if grid_type.get()=="Hexagonal grid" and j%2 else 0
            for i in range(math.ceil((min(x for x,y0 in boundary)-shift)/px),math.floor((max(x for x,y0 in boundary)-shift)/px)+1):
                x=i*px+shift
                if inside(x,y):yield x,y
        return
    maxr=p["outer"]-oc-radius;minr=p["inner"]+ic+radius if p["inner"] else 0
    if maxr<minr:return
    ny=math.floor(maxr/py)
    for j in range(-ny,ny+1):
        y=j*py;xmax=math.sqrt(max(0,maxr*maxr-y*y));shift=px/2 if grid_type.get()=="Hexagonal grid" and j%2 else 0
        for i in range(math.ceil((-xmax-shift-1e-8)/px),math.floor((xmax-shift+1e-8)/px)+1):
            x=i*px+shift
            if x*x+y*y>=minr*minr-1e-8:yield x,y

# STL geometry
def circle_segments(radius,tol):
    if radius<=0 or tol>=radius:return 12
    return max(12,math.ceil(2*PI/(2*math.acos(max(-1,min(1,1-tol/radius))))))
def box_triangles(x0,x1,y0,y1,z0,z1):
    q=[(x0,y0,z0),(x1,y0,z0),(x1,y1,z0),(x0,y1,z0),(x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)]
    for a,b,c,d in [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:yield q[a],q[b],q[c];yield q[a],q[c],q[d]
def circular_triangles(outer,inner,z0,top,n,radial=1):
    def pt(r,j,z):a=2*PI*j/n;return(r*math.cos(a),r*math.sin(a),z)
    radii=[inner+(outer-inner)*k/radial for k in range(radial+1)]
    for k in range(radial):
        r0,r1=radii[k:k+2]
        for j in range(n):
            j1=(j+1)%n;a,b,c,d=pt(r0,j,top(r0)),pt(r1,j,top(r1)),pt(r1,j1,top(r1)),pt(r0,j1,top(r0));yield a,b,c
            if r0:yield a,c,d
            a,b,c,d=pt(r0,j,z0),pt(r1,j,z0),pt(r1,j1,z0),pt(r0,j1,z0);yield a,c,b
            if r0:yield a,d,c
    for j in range(n):
        j1=(j+1)%n;a,b,c,d=pt(outer,j,z0),pt(outer,j1,z0),pt(outer,j1,top(outer)),pt(outer,j,top(outer));yield a,b,c;yield a,c,d
        if inner:
            a,b,c,d=pt(inner,j,z0),pt(inner,j,top(inner)),pt(inner,j1,top(inner)),pt(inner,j1,z0);yield a,b,c;yield a,c,d
def revolved_triangles(profile,n):
    def v(r,z,j):a=2*PI*j/n;return(r*math.cos(a),r*math.sin(a),z)
    for (za,ra),(zb,rb) in zip(profile,profile[1:]):
        for j in range(n):
            j1=(j+1)%n;a,b,c,d=v(ra,za,j),v(ra,za,j1),v(rb,zb,j1),v(rb,zb,j);yield a,b,c
            if rb>1e-10:yield a,c,d
    z,r=profile[0]
    for j in range(n):yield (0,0,z),v(r,z,(j+1)%n),v(r,z,j)
    z,r=profile[-1]
    if r>1e-10:
        for j in range(n):yield (0,0,z),v(r,z,j),v(r,z,(j+1)%n)
def model_triangles(p,tol,positions,profile):
    if polygon_outline(p):yield from polygon_triangles(polygon_outline(p),0,p["thick"])
    elif p["rect"]:yield from box_triangles(-p["rect"][0]/2,p["rect"][0]/2,-p["rect"][1]/2,p["rect"][1]/2,0,p["thick"])
    else:
        radial=1 if p["sphere"] is None else max(1,math.ceil((p["outer"]-p["inner"])/math.sqrt(max(1e-12,8*p["sphere"]*tol))))
        yield from circular_triangles(p["outer"],p["inner"],0,lambda r:surface_height(r,p),circle_segments(p["outer"],tol),radial)
    if p["support"]:
        s=p["support"];yield from circular_triangles(s["outer"],s["inner"],-s["height"],lambda r:0,circle_segments(s["outer"],tol))
    if p["ext"]:
        e=extension_geometry(p);yield from box_triangles(e["x0"],e["x1"],e["y0"],e["y1"],e["z0"],e["z1"])
    if p["wall"]:
        yield from wall_triangles(p,tol)
    if positions:
        n=circle_segments(max(r for z,r in profile),tol)
        for x,y in positions:
            zb=surface_height(math.hypot(x,y),p)
            for a,b,c in revolved_triangles(profile,n):yield transform_vertex(a,x,y,zb,p),transform_vertex(b,x,y,zb,p),transform_vertex(c,x,y,zb,p)
def normal(a,b,c):
    u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)];n=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]);L=math.sqrt(sum(x*x for x in n));return None if L<1e-20 else tuple(x/L for x in n)
def write_stl(path,triangles,limit):
    count=0
    with open(path,"wb") as f:
        f.write(b"TinyWiny Abstract STL - coordinates in mm".ljust(80,b" "));f.write(struct.pack("<I",0))
        for a,b,c in triangles:
            n=normal(a,b,c)
            if n is None:continue
            count+=1
            if count>limit:raise ValueError("STL triangle limit exceeded.")
            f.write(struct.pack("<12fH",*n,*[q/1000 for q in a],*[q/1000 for q in b],*[q/1000 for q in c],0))
        f.seek(80);f.write(struct.pack("<I",count))
    return count

# Exact build
def build_document():
    p=parameters(); profile=pillar_profile() if pillars_on.get() else []; positions=list(iter_positions(p,profile)) if pillars_on.get() else []
    substrate={"type":substrate_type.get(),"outer_radius":p["outer"],"inner_radius":p["inner"],"thickness":p["thick"],"rectangle_size":p["rect"],"polygon_vertices":polygon_outline(p),"diamond_angle_degrees":p["diamond_angle"],"sphere_radius":p["sphere"],"origin":[0,0,0],"top_surface":{"type":"sphere" if p["sphere"] else "plane","height_rule":"TinyWiny surface_height v1"}}
    placements=[]
    if twb_expand_positions.get():
        for i,(x,y) in enumerate(positions):
            z=surface_height(math.hypot(x,y),p); placements.append({"id":i,"position":[x,y,z],"surface_normal":list(surface_normal(x,y,p))})
    doc={"format":TWB_FORMAT,"format_version":TWB_VERSION,"generator":{"name":"TinyWiny Abstract","version":APP_VERSION},"created_utc":datetime.now(timezone.utc).isoformat(),"units":"micrometers","coordinate_system":{"handedness":"right","axes":{"x":"right","y":"forward","z":"up"},"origin":"substrate center at bottom plane"},"model":{"substrate":substrate,"lower_support":p["support"],"side_extension":extension_geometry(p),"perimeter_wall":p["wall"],"pillars":{"enabled":pillars_on.get(),"type":pillar_type.get(),"embed_depth":PILLAR_EMBED_DEPTH_UM,"profile_z_radius":[list(q) for q in profile],"array":array_recipe(p,profile) if profile else None,"count":len(positions),"placements_expanded":twb_expand_positions.get(),"placements":placements}},"source_parameters":{"substrate_type":substrate_type.get(),"pillar_type":pillar_type.get(),"cylindrical":{"diameter":number(pillar_d,"Pillar diameter",True),"cylinder_height":number(cylinder_h,"Cylinder height",True),"cap_height":0.0} if pillars_on.get() else None},"bounds":model_bounds(p,profile,positions)}
    canonical=json.dumps(doc,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8");doc["integrity"]={"algorithm":"sha256","scope":"document without integrity","sha256":hashlib.sha256(canonical).hexdigest()}
    return doc
def model_bounds(p,profile,positions):
    if polygon_outline(p):
        polygon=polygon_outline(p);xmin=min(x for x,y in polygon);xmax=max(x for x,y in polygon);ymin=min(y for x,y in polygon);ymax=max(y for x,y in polygon)
    elif p["rect"]: xmin,xmax=-p["rect"][0]/2,p["rect"][0]/2;ymin,ymax=-p["rect"][1]/2,p["rect"][1]/2
    else:xmin=xmin0=-p["outer"];xmax=p["outer"];ymin=-p["outer"];ymax=p["outer"]
    zmin=-p["support"]["height"] if p["support"] else 0;zmax=surface_height(0,p)
    if p["ext"]:
        e=extension_geometry(p);xmin=min(xmin,e["x0"]);xmax=max(xmax,e["x1"]);ymin=min(ymin,e["y0"]);ymax=max(ymax,e["y1"]);zmin=min(zmin,e["z0"]);zmax=max(zmax,e["z1"])
    if p["wall"]:
        wall=p["wall"]; zmax=max(zmax,surface_height(0,p)+wall["height"])
    if positions and profile:
        rr=max(r for z,r in profile);zzmin=min(z for z,r in profile);zzmax=max(z for z,r in profile)
        xmin=min(xmin,min(x for x,y in positions)-rr);xmax=max(xmax,max(x for x,y in positions)+rr);ymin=min(ymin,min(y for x,y in positions)-rr);ymax=max(ymax,max(y for x,y in positions)+rr)
        for x,y in positions:
            zb=surface_height(math.hypot(x,y),p);zmin=min(zmin,zb+zzmin);zmax=max(zmax,zb+zzmax)
    return {"min":[xmin,ymin,zmin],"max":[xmax,ymax,zmax]}
def export_twb():
    temp=None
    try:
        path=safe_path(twb_path.get(),[".twbuild"]);doc=build_document()
        if path.exists() and not messagebox.askyesno("Overwrite","Replace existing .twbuild file?"):return
        temp=path.with_name(path.name+".partial");temp.write_text(json.dumps(doc,indent=2,ensure_ascii=False),encoding="utf-8");os.replace(temp,path)
        messagebox.showinfo("Build export complete",f"Saved:\n{path}\n\nPillars: {doc['model']['pillars']['count']:,}\nSize: {path.stat().st_size/1048576:.2f} MB")
    except Exception as exc:
        if temp:
            try:temp.unlink(missing_ok=True)
            except OSError:pass
        messagebox.showerror("Build export failed",str(exc))
def export_stl():
    temp=None
    try:
        p=parameters();tol=number(stl_chord,"STL tolerance",True);limitf=number(stl_limit,"STL triangle limit",True);limit=int(limitf)
        if limit!=limitf:raise ValueError("Triangle limit must be an integer.")
        path=safe_path(stl_path.get(),[".stl"]);profile=[];positions=[]
        if pillars_on.get() and stl_pillars.get():profile=pillar_profile();positions=list(iter_positions(p,profile))
        if not messagebox.askyesno("Export STL",f"Save STL to:\n{path}\n\nPillars: {len(positions):,}\nChord tolerance: {tol:g} µm\nContinue?"):return
        if path.exists() and not messagebox.askyesno("Overwrite","Replace existing STL?"):return
        temp=path.with_name(path.name+".partial");count=write_stl(temp,model_triangles(p,tol,positions,profile),limit);os.replace(temp,path);messagebox.showinfo("STL complete",f"Saved:\n{path}\n\nTriangles: {count:,}")
    except Exception as exc:
        if temp:
            try:temp.unlink(missing_ok=True)
            except OSError:pass
        messagebox.showerror("STL export failed",str(exc))

# Simple 2D preview and actions
def calculate():
    try:
        p=parameters();profile=pillar_profile() if pillars_on.get() else [];n=sum(1 for _ in iter_positions(p,profile)) if profile else 0;result_var.set(f"Valid pillars: {n:,}")
    except Exception as exc:messagebox.showerror("Calculation error",str(exc))
def preview_2d():
    try:
        p=parameters();profile=pillar_profile() if pillars_on.get() else [];pts=list(iter_positions(p,profile)) if profile else []
        w=tk.Toplevel(root);w.title("TinyWiny Abstract - Top View");w.geometry("800x800");c=tk.Canvas(w,bg="white");c.pack(fill="both",expand=True)
        def draw(_=None):
            c.delete("all");W=max(c.winfo_width(),10);H=max(c.winfo_height(),10);R=max(p["outer"],p["support"]["outer"] if p["support"] else 0);xmin,xmax=(-p["rect"][0]/2,p["rect"][0]/2) if p["rect"] else (-R,R);ymin,ymax=(-p["rect"][1]/2,p["rect"][1]/2) if p["rect"] else (-R,R)
            if p["ext"]:xmax=max(xmax,extension_geometry(p)["x1"])
            s=min(.88*W/(xmax-xmin),.88*H/(ymax-ymin));cx=W/2-(xmin+xmax)/2*s;cy=H/2
            if polygon_outline(p):
                poly=polygon_outline(p);c.create_polygon(*[q for x,y in poly for q in (cx+x*s,cy-y*s)],fill="#e6eef8",outline="#1d456c",width=2)
            elif p["rect"]:c.create_rectangle(cx-p["rect"][0]/2*s,cy-p["rect"][1]/2*s,cx+p["rect"][0]/2*s,cy+p["rect"][1]/2*s,fill="#e6eef8",outline="#1d456c",width=2)
            else:
                c.create_oval(cx-p["outer"]*s,cy-p["outer"]*s,cx+p["outer"]*s,cy+p["outer"]*s,fill="#e6eef8",outline="#1d456c",width=2)
                if p["inner"]:c.create_oval(cx-p["inner"]*s,cy-p["inner"]*s,cx+p["inner"]*s,cy+p["inner"]*s,fill="white",outline="#1d456c",width=2)
            if p["wall"]:
                thickness=p["wall"]["thickness"]
                if polygon_outline(p):
                    poly=polygon_outline(p);innerpoly=inset_polygon(poly,thickness)
                    for points,width in ((poly,4),(innerpoly,2)):
                        c.create_polygon(*[q for x,y in points for q in (cx+x*s,cy-y*s)],fill="",outline="#b86d34",width=width)
                elif p["rect"]:
                    x=p["rect"][0]/2;y=p["rect"][1]/2
                    c.create_rectangle(cx-x*s,cy-y*s,cx+x*s,cy+y*s,outline="#b86d34",width=4)
                else:
                    outer=p["outer"]
                    c.create_oval(cx-outer*s,cy-outer*s,cx+outer*s,cy+outer*s,outline="#b86d34",width=4)
                    r=outer-thickness
                    c.create_oval(cx-r*s,cy-r*s,cx+r*s,cy+r*s,outline="#b86d34",width=2)
            rr=max((r for z,r in profile),default=0)
            # Draw every pillar: skipping every second point breaks the visual grid alignment.
            for x,y in pts:c.create_oval(cx+x*s-max(1,rr*s),cy-y*s-max(1,rr*s),cx+x*s+max(1,rr*s),cy-y*s+max(1,rr*s),fill="#167e8b",outline="")
            c.create_text(10,10,anchor="nw",text=f"Pillars: {len(pts):,}",font=("Arial",11,"bold"))
        c.bind("<Configure>",draw)
    except Exception as exc:messagebox.showerror("Preview error",str(exc))

active_page = 'Previews & calculation'
def preview_3d(kind):
    try:
        import matplotlib
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        p=parameters()
        if kind == "Pillar":
            profile=pillar_profile()
            triangles=list(revolved_triangles(profile, 48))
        elif kind == "Scaffold":
            if not p["support"]:
                messagebox.showinfo("Scaffold", "The lower support/scaffold is disabled. Enable it in Bottom support / scaffold.")
                return
            q=dict(p);q["rect"]=None;q["outer"]=p["support"]["outer"];q["inner"]=p["support"]["inner"];q["sphere"]=None;q["thick"]=0;q["ext"]=None;q["wall"]=None
            s=p["support"]
            triangles=list(circular_triangles(s["outer"],s["inner"],-s["height"],lambda r:0,circle_segments(s["outer"],4)))
        else:
            triangles=list(model_triangles(p, max(2,p["outer"]/90), [], []))
        # 3D body preview intentionally omits micropillars, but includes support, side extension and wall.
        if len(triangles)>18000:
            stride=max(1,math.ceil(len(triangles)/18000));triangles=triangles[::stride]
        w=tk.Toplevel(root);w.title("TinyWiny 3D - "+kind);w.geometry("940x760")
        fig=Figure(figsize=(9,7),dpi=100);ax=fig.add_subplot(111,projection="3d")
        poly=Poly3DCollection(triangles, alpha=0.88, linewidths=0.12, edgecolors="#49657b")
        poly.set_facecolor("#8db3cb");ax.add_collection3d(poly)
        verts=[v for tri in triangles for v in tri]
        if verts:
            mins=[min(v[i] for v in verts) for i in range(3)]
            maxs=[max(v[i] for v in verts) for i in range(3)]
            centers=[(a+b)/2 for a,b in zip(mins,maxs)]
            radius=max(maxs[i]-mins[i] for i in range(3))/2 or 1
            ax.set_xlim(centers[0]-radius,centers[0]+radius)
            ax.set_ylim(centers[1]-radius,centers[1]+radius)
            ax.set_zlim(centers[2]-radius,centers[2]+radius)
        ax.set_xlabel("X (µm)");ax.set_ylabel("Y (µm)");ax.set_zlabel("Z (µm)")
        ax.view_init(elev=25,azim=-55)
        canvas3=FigureCanvasTkAgg(fig,master=w);canvas3.draw();canvas3.get_tk_widget().pack(fill="both",expand=True)
        toolbar=NavigationToolbar2Tk(canvas3,w);toolbar.update()
    except ImportError:
        messagebox.showerror("3D preview", "Matplotlib is required. Install with: py -m pip install matplotlib")
    except Exception as exc:
        messagebox.showerror("3D preview error",str(exc))

result_frame=section("7. Calculation, Preview and Export")
result_var=tk.StringVar(value="Pillar count not calculated.");ttk.Label(result_frame,textvariable=result_var).pack(anchor="w",pady=6)
ttk.Button(result_frame,text="Calculate Pillars",command=calculate).pack(fill="x",pady=3)
ttk.Button(result_frame,text="Preview Top View (2D)",command=preview_2d).pack(fill="x",pady=3)
ttk.Button(result_frame,text="Preview Entire Body (3D, no micropillars)",command=lambda:preview_3d("Body")).pack(fill="x",pady=3)
ttk.Button(result_frame,text="Preview One Micropillar (3D)",command=lambda:preview_3d("Pillar")).pack(fill="x",pady=3)
ttk.Button(result_frame,text="Preview Scaffold / Lower Support (3D)",command=lambda:preview_3d("Scaffold")).pack(fill="x",pady=3)
ttk.Button(stl_frame,text="EXPORT BINARY STL",command=export_stl).pack(fill="x",pady=9)
ttk.Button(twb_frame,text="EXPORT EXACT .TWBUILD",command=export_twb).pack(fill="x",pady=9)

root.mainloop()
