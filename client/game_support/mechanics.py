"""Client-side display geometry only; world simulation remains on the server."""
import math
from .config import OPAQUE

def has_los(grid, x0, y0, x1, y1):
    dx, dy = abs(x1-x0), abs(y1-y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx-dy; x, y = x0, y0
    while True:
        if (x,y) == (x1,y1): return True
        if (x,y) != (x0,y0) and grid[y][x] in OPAQUE: return False
        e2 = 2*err
        if e2 > -dy: err -= dy; x += sx
        if e2 < dx: err += dx; y += sy

def compute_visible(grid, px, py, radius):
    vis = set(); y0=max(0,py-radius); y1=min(len(grid),py+radius+1)
    x0=max(0,px-radius); x1=min(len(grid[0]),px+radius+1); r2=radius*radius
    for y in range(y0,y1):
        for x in range(x0,x1):
            if (x-px)**2+(y-py)**2 <= r2 and has_los(grid,px,py,x,y): vis.add((x,y))
    return vis

def angle_of(dx,dy): return math.degrees(math.atan2(dy,dx)) % 360
def angle_diff(a,b):
    d=abs(a-b)%360
    return min(d,360-d)
X_SCALE=1.0
def in_reach(dx,dy,reach=1): return bool(dx or dy) and math.hypot(dx*X_SCALE,dy) <= reach+0.5
def entity_at(entities,x,y):
    return next((e for e in entities if getattr(e,'hp',1)>0 and e.x==x and e.y==y),None)
def melee_cells(grid,x,y,angle,reach=1,spread=45):
    cells=set()
    for dy in range(-reach,reach+1):
        for dx in range(-reach,reach+1):
            if not in_reach(dx,dy,reach): continue
            nx,ny=x+dx,y+dy
            if not (0<=ny<len(grid) and 0<=nx<len(grid[0])) or grid[ny][nx] in OPAQUE: continue
            if angle_diff(angle_of(dx,dy),angle)>spread: continue
            if has_los(grid,x,y,nx,ny): cells.add((nx,ny))
    return cells
def melee_target(grid,entities,x,y,angle,reach=1,spread=45):
    best=None; best_key=None
    for e in entities:
        dx,dy=e.x-x,e.y-y
        if e.kind=='chest' or not in_reach(dx,dy,reach): continue
        diff=angle_diff(angle_of(dx,dy),angle)
        if diff>spread or not has_los(grid,x,y,e.x,e.y): continue
        key=(max(abs(dx),abs(dy)),diff)
        if best_key is None or key<best_key: best,best_key=e,key
    return best
def ray_path(grid,entities,x,y,angle,max_range):
    r=math.radians(angle); c,s=math.cos(r),math.sin(r)
    t_max=(max_range+0.5)/math.hypot(c*X_SCALE,s)
    cells=[]; seen={(x,y)}; t=0.25
    while t<=t_max+1e-9:
        cx=x+math.floor(c*t+0.5); cy=y+math.floor(s*t+0.5); t+=0.25
        if (cx,cy) in seen: continue
        seen.add((cx,cy))
        if not in_reach(cx-x,cy-y,max_range): break
        if not (0<=cy<len(grid) and 0<=cx<len(grid[0])) or grid[cy][cx] in OPAQUE: break
        cells.append((cx,cy)); target=entity_at(entities,cx,cy)
        if target and target.kind!='chest': return cells,target
    return cells,None
def ring_cells(cells,px,py,reach):
    return {(x,y) for x,y in cells if any((x+dx,y+dy)!=(px,py) and not in_reach(x+dx-px,y+dy-py,reach) for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)))}
