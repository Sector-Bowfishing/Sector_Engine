/* Exact straight-line fetch: for each point, distance to the first polygon edge along 120 FROM-bearings (0 = N, clockwise, 3 deg).
   Edges are given in local metres (x east, y north). Built and called by wind_shelter_robustness.py. */
#include <math.h>
#define NB 120
static const double TAU = 6.283185307179586;
int inside(const double *e, long n, double px, double py) {
  int c = 0;
  for (long i = 0; i < n; i++) {
    double x1 = e[4*i], y1 = e[4*i+1], x2 = e[4*i+2], y2 = e[4*i+3];
    if ((y1 > py) != (y2 > py) && px < (x2 - x1) * (py - y1) / (y2 - y1) + x1) c = !c;
  }
  return c;
}
void fetch(const double *e, long n, const double *p, long m, double cap, float *out) {
  double st = TAU / NB;
  for (long k = 0; k < m; k++) {
    double d[NB]; for (int b = 0; b < NB; b++) d[b] = cap;
    for (long i = 0; i < n; i++) {
      double x1 = e[4*i]-p[2*k], y1 = e[4*i+1]-p[2*k+1], x2 = e[4*i+2]-p[2*k], y2 = e[4*i+3]-p[2*k+1];
      double a1 = atan2(x1, y1), a2 = atan2(x2, y2), da = a2 - a1;
      if (da > M_PI) da -= TAU; if (da < -M_PI) da += TAU;
      double lo = da >= 0 ? a1 : a1 + da, hi = da >= 0 ? a1 + da : a1;
      double cr = x1 * y2 - x2 * y1;                       /* 2 x triangle area */
      for (long b = (long)ceil(lo / st - 1e-9); b <= (long)floor(hi / st + 1e-9); b++) {
        double s = sin(b * st), c = cos(b * st), den = s * (y2 - y1) - c * (x2 - x1);
        if (fabs(den) < 1e-12) continue;
        double t = (x1 * (y2 - y1) - y1 * (x2 - x1)) / den; (void)cr;
        int q = (int)(((b % NB) + NB) % NB);
        if (t > 0 && t < d[q]) d[q] = t;
      }
    }
    for (int b = 0; b < NB; b++) out[k*NB+b] = (float)d[b];
  }
}
