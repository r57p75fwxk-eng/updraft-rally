// Cloud pictures for Sim Look: a small volume renderer (no libraries needed).
// Builds each cloud from rising puffs, carves "cauliflower" billows with cellular noise, then marches light through it:
// direct sun with self-shadowing, light bounced many times inside the cloud, blue sky from above and dim green-grey from below.
//   g++ -O3 -march=native -ffast-math -fopenmp blender/render_clouds.cpp -o /tmp/clouds && /tmp/clouds <out folder>
// Writes storm1/storm2 (dark thunderstorm cells), storm1f/storm2f (lightning, on black) as .pam pictures (linear light, straight alpha);
// blender/pack_clouds.py turns those into the .webp files the game loads.
#include <cstdio>
#include <cmath>
#include <vector>
#include <string>
#include <random>
#include <algorithm>
#include <cstdint>
using namespace std;
struct V { float x, y, z; V operator+(V b) const { return {x+b.x,y+b.y,z+b.z}; } V operator-(V b) const { return {x-b.x,y-b.y,z-b.z}; } V operator*(float s) const { return {x*s,y*s,z*s}; } };
static float dot(V a, V b){ return a.x*b.x+a.y*b.y+a.z*b.z; } static float len(V a){ return sqrtf(dot(a,a)); }
static uint32_t hs(int x,int y,int z,int s){ uint32_t h = x*374761393u + y*668265263u + z*2147483647u + s*1274126177u; h=(h^(h>>13))*1274126177u; h^=h>>16; h*=2654435769u; return h^(h>>15); }
static float cell(V p,int s){ int X=floorf(p.x),Y=floorf(p.y),Z=floorf(p.z); float m=9; for(int k=-1;k<=1;k++)for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){ uint32_t h=hs(X+i,Y+j,Z+k,s); V q={X+i+(h&1023)/1023.f,Y+j+((h>>10)&1023)/1023.f,Z+k+((h>>20)&1023)/1023.f}; V d=q-p; m=min(m,dot(d,d)); } return sqrtf(m); }
static float vn(V p,int s){ int X=floorf(p.x),Y=floorf(p.y),Z=floorf(p.z); float f=p.x-X,g=p.y-Y,h=p.z-Z; f=f*f*(3-2*f); g=g*g*(3-2*g); h=h*h*(3-2*h); auto H=[&](int i,int j,int k){return (hs(X+i,Y+j,Z+k,s)&0xffff)/65535.f;}; auto L=[](float a,float b,float t){return a+(b-a)*t;};
  return L(L(L(H(0,0,0),H(1,0,0),f),L(H(0,1,0),H(1,1,0),f),g),L(L(H(0,0,1),H(1,0,1),f),L(H(0,1,1),H(1,1,1),f),g),h); }
struct Puff { V c; float r; };
struct Cloud { vector<Puff> p; float base, edge, sigma; int seed; float wob; 
  float coarse(V q) const { float s=0; for(auto&b:p){ float d=len(q-b.c)-b.r; s+=expf(-d*7.f/ (b.r+.12f)); } return -logf(s+1e-9f)*.055f*2.2f; }
  float dens(V q, bool fine) const { float d=coarse(q); if(d>.42f) return 0; V w={vn(q*2.2f,seed+9)-.5f,vn(q*2.2f,seed+10)-.5f,vn(q*2.2f,seed+11)-.5f}; q=q+w*.16f*wob;
    float b=(.55f-cell(q*3.3f,seed))*.34f+(.55f-cell(q*7.0f,seed+1))*.21f; if(fine) b+=(.55f-cell(q*15.f,seed+2))*.105f+(.55f-cell(q*33.f,seed+3))*.05f;
    d-=b; float fl=(q.y-base+(vn({q.x*5,0,q.z*5},seed+5)-.5f)*.07f)/.06f; float v=min(1.f,max(0.f,-d/edge)); return v*min(1.f,max(0.f,fl)); } };
static V SUN; 
static void render(const Cloud&C,int W,int H,float sx,float sy,float cy,float sunI,V amb,V gnd,vector<float>&out,vector<float>*flash,V fl,float dark){
  out.assign(W*H*4,0); if(flash) flash->assign(W*H*4,0); const int N=150; float dz=2.2f/N;
  #pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<H;j++) for(int i=0;i<W;i++){ float X=((i+.5f)/W-.5f)*sx,Y=(.5f-(j+.5f)/H)*sy+cy; float T=1; V L={0,0,0}; float F=0; float jit=(hs(i,j,0,77)&255)/255.f;
    for(int k=0;k<N&&T>.005f;k++){ V q={X,Y,1.1f-(k+jit)*dz}; float d=C.dens(q,true); if(d<=.001f) continue; float s=d*C.sigma;
      float od=0,st=.02f; V l=q; for(int m=0;m<11;m++){ l=l+SUN*st; od+=C.dens(l,m<4)*st; st*=1.42f; } od*=C.sigma;
      float up=0; st=.05f; l=q; for(int m=0;m<5;m++){ l=l+V{0.1f,1,.25f}*st; up+=C.dens(l,false)*st; st*=1.7f; } up*=C.sigma;
      float sun=.62f*expf(-od)+.30f*expf(-od*.30f)+.08f*expf(-od*.08f); sun*=(1-.55f*expf(-s*.9f))*sunI*(.25f+.75f*min(1.f,max(0.f,(q.y-C.base)/.55f)));                     // "powder" darkening in the creases
      float a=.10f+.90f*expf(-up*.16f), hh=min(1.f,max(0.f,(q.y-C.base)/1.1f)); V c={sun*1.0f,sun*.945f,sun*.86f}; c=c+amb*(a*(.35f+.65f*hh))+gnd*(1-hh)*.6f; c=c*dark;
      float tr=expf(-s*dz); L=L+c*(T*(1-tr)); if(flash){ V e=q-fl; float r2=dot(e,e); F+=T*(1-tr)*(.03f/(r2+.02f))*expf(-sqrtf(r2)*1.6f); } T*=tr; }
    float A=1-T; float*o=&out[(j*W+i)*4]; if(A>.002f){ o[0]=L.x/A;o[1]=L.y/A;o[2]=L.z/A; } o[3]=A; if(flash){ float*f=&(*flash)[(j*W+i)*4]; f[0]=F*.78f; f[1]=F*.86f; f[2]=F; f[3]=1; } } }
static void save(const string&f,vector<float>&a,int W,int H){ FILE*o=fopen(f.c_str(),"wb"); fprintf(o,"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 65535\nTUPLTYPE RGB_ALPHA\nENDHDR\n",W,H); vector<unsigned char>b(a.size()*2); for(size_t i=0;i<a.size();i++){ int v=min(65535,max(0,int(a[i]/((i&3)==3?1.f:2.f)*65535+.5f))); b[i*2]=v>>8; b[i*2+1]=v&255; } fwrite(b.data(),1,b.size(),o); fclose(o); printf("%s\n",f.c_str()); }
int main(int c,char**v){ string O=c>1?v[1]:"."; { float e=38*M_PI/180; SUN={.59f*cosf(e),sinf(e),.807f*cosf(e)}; SUN=SUN*(1/len(SUN)); }
  for(int n=1;n<=2;n++){ mt19937 g(n*7+4); auto u=[&](float a,float b){return a+(b-a)*(g()&0xffffff)/16777215.f;}; Cloud C; C.base=0; C.edge=.075f; C.sigma=30; C.seed=n*100; C.wob=1;
    for(int i=0;i<9;i++){ float x=-.72f+1.44f*i/8+u(-.05f,.05f); C.p.push_back({{x,.16f+u(0,.05f),u(-.25f,.25f)},.20f*(1-.35f*fabsf(x))+u(0,.05f)}); }          // broad shelf
    for(int i=0;i<7;i++){ float t=i/6.f; C.p.push_back({{u(-.2f,.2f)+(n==1?-.08f:.12f),.34f+.52f*t,u(-.15f,.15f)},.27f-.09f*t}); }                                          // towers
    for(int i=0;i<4;i++) C.p.push_back({{(i&1?1:-1)*u(.28f,.45f),.36f+u(0,.16f),u(-.1f,.2f)},u(.13f,.2f)});
    int S=768; vector<float> im,fs; render(C,S,S,2.1f,2.1f,.12f,3.0f,{.50f,.62f,.85f},{.03f,.04f,.05f},im,&fs,{n==1?.1f:-.15f,.30f,.25f},.30f);
    // rain curtains under the base, and the bolt
    vector<float> bolt(S*S,0); float bx=n==1?.12f:-.16f,by=.06f; for(int seg=0;seg<46;seg++){ float nx=bx+u(-.045f,.045f),ny=by-u(.012f,.030f); for(int q=0;q<30;q++){ float t=q/30.f,px=((bx+(nx-bx)*t)/2.1f+.5f)*S,py=(.5f-((by+(ny-by)*t)-.12f)/2.1f)*S; for(int dy=-22;dy<=22;dy++)for(int dx=-22;dx<=22;dx++){ int X=px+dx,Y=py+dy; if(X<0||Y<0||X>=S||Y>=S) continue; float r=hypotf(X+.5f-px,Y+.5f-py); bolt[Y*S+X]=max(bolt[Y*S+X],expf(-r*r/2.2f)*2.f+.16f*expf(-r/7.f)); } } bx=nx; by=ny; if(by<-.72f) break; }
    for(int j=0;j<S;j++)for(int i=0;i<S;i++){ float X=((i+.5f)/S-.5f)*2.1f,Y=(.5f-(j+.5f)/S)*2.1f+.12f; float*o=&im[(j*S+i)*4],*f=&fs[(j*S+i)*4];
      float top=min(1.f,max(0.f,(.10f-Y)/.12f)),bot=min(1.f,max(0.f,(Y+.86f)/.75f)),wd=1-min(1.f,max(0.f,(fabsf(X)-.42f)/.26f)); float sl=X+Y*.10f; float r=.45f*vn({sl*7,Y*.5f,0},n+50)+.35f*vn({sl*30,Y*1.3f,3},n+51)+.2f*vn({sl*95,Y*3.f,3},n+52);
      float a=top*bot*wd*wd*(3-2*wd)*min(1.f,max(0.f,(r-.22f)*1.7f))*.95f; float A=o[3]+(1-o[3])*a; if(A>.002f){ float k=(1-o[3])*a/A; float rc[3]={.20f,.235f,.28f}; for(int q=0;q<3;q++) o[q]=o[q]*(1-k)+rc[q]*k; } o[3]=A;
      float b=bolt[j*S+i]*(1-.75f*(Y>.03f?min(1.f,(Y-.03f)*20):0)); f[0]=f[0]*.55f+b*.85f; f[1]=f[1]*.6f+b*.92f; f[2]=f[2]*.75f+b; f[3]=1; }
    save(O+"/storm"+to_string(n)+".pam",im,S,S); save(O+"/storm"+to_string(n)+"f.pam",fs,S,S); }
}
