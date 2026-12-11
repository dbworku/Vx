// Forward wasm32 C allocator calls to JS imports so tests observe sizes and frees.
#include <stddef.h>
#include <stdint.h>

#define IMPORT(name) __attribute__((import_module("allocator"), import_name(#name)))
IMPORT(malloc) extern void *obs_malloc(size_t);
IMPORT(calloc) extern void *obs_calloc(size_t, size_t);
IMPORT(realloc) extern void *obs_realloc(void *, size_t);
IMPORT(aligned_alloc) extern void *obs_aligned_alloc(size_t, size_t);
IMPORT(free) extern void obs_free(void *);

void *malloc(size_t n) { return obs_malloc(n); }
void *calloc(size_t n, size_t size) { return obs_calloc(n, size); }
void *realloc(void *p, size_t n) { return obs_realloc(p, n); }
void *aligned_alloc(size_t a, size_t n) { return obs_aligned_alloc(a, n); }
void free(void *p) { obs_free(p); }

// Vx function pointers keep 64-bit usize at indirect calls.
void *invoke(void *(*f)(uint64_t), uint64_t n) { return f(n); }
void abort(void) { __builtin_trap(); }
ptrdiff_t write(int fd, const void *p, size_t n) {
  (void)fd; (void)p;
  return (ptrdiff_t)n;
}
