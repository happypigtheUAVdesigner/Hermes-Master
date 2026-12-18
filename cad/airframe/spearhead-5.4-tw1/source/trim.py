"""VLM trim check: CL, Cm about CG with elevon deflection (flat plate, small angles)."""
import sys, pickle, json, numpy as np
sys.path.insert(0,'.'); sys.path.insert(0,'.')
from vlm import planform_from_poly
from shapely.ops import unary_union
import geomTW as G
G.ROOT.update(json.load(open('root_tables.json'))['R'])
P=pickle.load(open('planforms.pkl','rb'))
full=unary_union(list(P.values())).buffer(0.5).buffer(-0.5)

def lattice(ys, le, te, hinge_x_of_y, nc=12):
    pans=[]
    for j in range(len(ys)-1):
        for i in range(nc):
            f0=i/nc; f1=(i+1)/nc
            xa=le[j]+(te[j]-le[j])*f0; xb=le[j+1]+(te[j+1]-le[j+1])*f0
            xa1=le[j]+(te[j]-le[j])*f1; xb1=le[j+1]+(te[j+1]-le[j+1])*f1
            A=np.array([xa+0.25*(xa1-xa), ys[j]]); B=np.array([xb+0.25*(xb1-xb), ys[j+1]])
            cx=0.5*((xa+0.75*(xa1-xa))+(xb+0.75*(xb1-xb))); cy=0.5*(ys[j]+ys[j+1])
            area=0.5*((xa1-xa)+(xb1-xb))*(ys[j+1]-ys[j])
            hx=hinge_x_of_y(cy)
            pans.append((A,B,np.array([cx,cy]),area, hx is not None and cx>hx))
    return pans
def solve(pans, alpha, delta):
    n=len(pans)
    def vind(P,A,B):
        r0=B-A; r1=P-A; r2=P-B; cr=r1[0]*r2[1]-r1[1]*r2[0]
        s=0.0 if abs(cr)<1e-9 else (1/(4*np.pi))*cr/(cr**2)*np.dot(r0, r1/np.linalg.norm(r1)-r2/np.linalg.norm(r2))
        def semi(A,sg):
            dy=P[1]-A[1]; dx=P[0]-A[0]
            return 0.0 if abs(dy)<1e-9 else sg*(1/(4*np.pi*dy))*(1+dx/np.hypot(dx,dy))
        return s+semi(B,1)-semi(A,1)
    if not hasattr(solve,'M') or solve.n!=n:
        M=np.zeros((n,n))
        for i,p in enumerate(pans):
            for k,q in enumerate(pans): M[i,k]=vind(p[2],q[0],q[1])
        solve.M=M; solve.n=n
    rhs=-np.array([alpha+(delta if p[4] else 0.0) for p in pans])
    g=np.linalg.solve(solve.M,rhs)
    dy=np.array([p[1][1]-p[0][1] for p in pans]); xb=np.array([0.5*(p[0][0]+p[1][0]) for p in pans])
    L=g*dy; S=sum(p[3] for p in pans)
    return L.sum()*2/S, L, xb, S

def config_TW1():
    YR=136.0
    yc=np.concatenate([np.linspace(-YR,-64,8)[:-1],np.linspace(-64,64,9)[:-1],np.linspace(64,YR,8)])
    lec,tec=planform_from_poly(full,yc)
    yp=np.linspace(YR,500,15)[1:]
    lep=np.array([G.le_te(y)[0] for y in yp]); tep=np.array([G.le_te(y)[1] for y in yp])
    ys=np.concatenate([-yp[::-1],yc,yp]); le=np.concatenate([lep[::-1],lec,lep]); te=np.concatenate([tep[::-1],tec,tep])
    def hx(y):
        a=abs(y)
        if 68<=a<=132: return 608.0           # H1 elevons
        if G.P["ELEV_Y0"]<=a<=G.P["ELEV_Y1"]: return G.hinge(a)[0]
        return None
    return ys,le,te,hx
def config_53():
    ys=np.sort(np.concatenate([-np.linspace(250,64,24)[:-1],np.linspace(-64,64,9)[:-1],np.linspace(64,250,24)]))
    le,te=planform_from_poly(full,ys)
    def hx(y):
        a=abs(y)
        if 68<=a<=132 or 140<=a<=238: return 608.0
        return None
    return ys,le,te,hx
def analyse(name, cfg, cg_list, W_g, mac):
    ys,le,te,hx=cfg; solve.__dict__.pop('M',None)
    pans=lattice(ys,le,te,hx)
    CLa,La,xb,S=solve(pans,1.0,0.0); CLd,Ld,_,_=solve(pans,0.0,1.0)
    xnp=(La*xb).sum()/La.sum()
    # moments about x_ref (positive nose up = lift ahead of ref):  Cm = sum L*(xref-x)/(q S c)
    print(f"{name}: S={S/1e6:.4f} NP={xnp:.1f} MAC={mac:.0f} CLa={CLa:.2f}/rad CLd={CLd:.3f}/rad")
    for cg in cg_list:
        Cma=(La*(cg-xb)).sum()*2/(S*mac); Cmd=(Ld*(cg-xb)).sum()*2/(S*mac)
        SM=(xnp-cg)/mac
        for CL in (0.5,0.7,0.8):
            # solve CL = CLa a + CLd d ; 0 = Cma a + Cmd d  (Cm0 = 0: symmetric core, reflex tip ~0)
            A=np.array([[CLa,CLd],[Cma,Cmd]]); a,d=np.linalg.solve(A,[CL,0])
            print(f"   CG {cg:6.1f} SM {SM*100:5.1f}%  CL {CL:.1f}: alpha {np.degrees(a):5.1f} deg, elevon {np.degrees(d):6.1f} deg (+ = TE down)")
        W=W_g/1000*9.81
        print(f"      Vs(CLmax 0.7) = {np.sqrt(2*W/(1.18*S/1e6*0.7)):.1f} m/s  (W {W_g:.0f} g)")
    return xnp,S
if __name__=="__main__":
    analyse("5.3 wing, one pack", config_53(), [387.6], 3560, 434.3)
    analyse("TW1, one pack", config_TW1(), [391.9, 403.0, 407.1], 3764, 342.0)
