#include "config.h"

#define N 8                                   // object-like macro
#define M (N * 2 + 1)                         // a macro using another macro
#define SQUARE(x) ((x) * (x))                 // function-like macros
#define MAX(a, b) ((a) > (b) ? (a) : (b))

constexpr int K = 5;                          // not a macro: a C++ constant

int compute(int *x, int n) {
  int s = 0;
  for (int i = 0; i < N; i++)                 // bound: macro N
    s += SQUARE(x[i]);
  for (int j = 0; j < M; j += TILE)           // bound: macro M, step: TILE (config.h)
    s = MAX(s, x[j]);
  for (int k = 0; k < K; k++)                 // bound: constant K
    s += k;
  for (int l = 0; l < 3; l++)                 // bound: literal
    s -= l;
  for (int m = 0; m < n; m++)                 // bound: runtime value
    s += x[m];
#ifdef FAST
  s >>= 1;                                    // compiled with -DFAST
#else
  s /= 2;                                     // compiled otherwise
#endif
  return s;
}
