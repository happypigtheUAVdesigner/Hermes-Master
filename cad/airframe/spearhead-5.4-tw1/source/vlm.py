"""Flat-plate vortex lattice (horseshoes) for planform NP. Axes x aft, y starboard."""
import numpy as np
def planform_from_poly(poly, ys):
    from shapely.geometry import LineString
    le=[];te=[]
    for y in ys:
        L=LineString([(-100,y),(2000,y)]).intersection(poly)
        if L.is_empty: le.append(np.nan); te.append(np.nan); continue
        xs=[c[0] for g in getattr(L,'geoms',[L]) for c in g.coords]
        le.append(min(xs)); te.append(max(xs))
    return np.array(le),np.array(te)
def vlm(yedges, le_e, te_e, nc=12, twist_e=None):
    """yedges: spanwise strip edges (full span, increasing). le_e/te_e at edges. returns NP x, CLa per rad, S, MAC"""
    ns=len(yedges)-1
    if twist_e is None: twist_e=np.zeros_like(yedges)
    pans=[]
    for j in range(ns):
        for i in range(nc):
            f0=i/nc; f1=(i+1)/nc
            xa=le_e[j]+(te_e[j]-le_e[j])*f0; xb=le_e[j+1]+(te_e[j+1]-le_e[j+1])*f0
            xa1=le_e[j]+(te_e[j]-le_e[j])*f1; xb1=le_e[j+1]+(te_e[j+1]-le_e[j+1])*f1
            # bound vortex at 1/4 panel, control at 3/4
            A=np.array([xa+0.25*(xa1-xa), yedges[j]]); B=np.array([xb+0.25*(xb1-xb), yedges[j+1]])
            cx=0.5*((xa+0.75*(xa1-xa))+(xb+0.75*(xb1-xb))); cy=0.5*(yedges[j]+yedges[j+1])
            area=0.5*((xa1-xa)+(xb1-xb))*(yedges[j+1]-yedges[j])
            tw=0.5*(twist_e[j]+twist_e[j+1])
            pans.append((A,B,np.array([cx,cy]),area,tw,j))
    n=len(pans)
    def vind(P,A,B):
        # downwash (z) at P from horseshoe A->B with trailing legs to +inf x, unit gamma, planar
        def seg(P,A,B):
            r0=B-A; r1=P-A; r2=P-B
            cr=r1[0]*r2[1]-r1[1]*r2[0]
            if abs(cr)<1e-9: return 0.0
            return (1/(4*np.pi))*cr/(cr**2)*np.dot(r0, r1/np.linalg.norm(r1)-r2/np.linalg.norm(r2))
        def semi(P,A,sign):  # semi-infinite from A to +x
            dy=P[1]-A[1]; dx=P[0]-A[0]
            if abs(dy)<1e-9: return 0.0
            return sign*(1/(4*np.pi*dy))*(1+dx/np.hypot(dx,dy))
        return seg(P,A,B) + semi(P,B,+1) - semi(P,A,+1)
    M=np.zeros((n,n))
    for i,p in enumerate(pans):
        for k,q in enumerate(pans):
            M[i,k]=vind(p[2],q[0],q[1])
    res={}
    for case,alpha in (("a",1.0),):
        rhs=-np.array([ (alpha+0*p[4]) for p in pans])
        g=np.linalg.solve(M,rhs)
    # lift per panel ~ rho V gamma * dy ; V=1, rho=1
    dy=np.array([p[1][1]-p[0][1] for p in pans]); xb=np.array([0.5*(p[0][0]+p[1][0]) for p in pans])
    Lp=-g*dy*0+g*dy
    S=sum(p[3] for p in pans)
    L=Lp.sum(); xnp=(Lp*xb).sum()/L
    CLa=2*L/S  # alpha=1 rad, q=0.5
    # MAC
    ch=te_e-le_e; yy=yedges
    c=0.5*(ch[:-1]+ch[1:]); w=np.diff(yy)
    mac=(c**2*w).sum()/(c*w).sum()
    # spanwise loading per strip
    strip=np.zeros(ns)
    for v,p in zip(Lp,pans): strip[p[5]]+=v
    return dict(np=xnp,CLa=abs(CLa),S=S,mac=mac,strip=strip)
