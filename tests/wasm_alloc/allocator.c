// The allocator definitions use the wasm32 C ABI. Forward each call to the
// test so it can observe argument values, returned addresses and frees.
#include <stddef.h>
#include <stdint.h>

#define OBSERVE(name)                                                          \
  __attribute__((import_module("allocator"), import_name(#name)))

OBSERVE(malloc) extern void *observe_malloc(size_t);
OBSERVE(calloc) extern void *observe_calloc(size_t, size_t);
OBSERVE(realloc) extern void *observe_realloc(void *, size_t);
OBSERVE(aligned_alloc) extern void *observe_aligned_alloc(size_t, size_t);
OBSERVE(free) extern void observe_free(void *);
OBSERVE(write) extern ptrdiff_t observe_write(int, const void *, size_t);

void *malloc(size_t n) { return observe_malloc(n); }
void *calloc(size_t n, size_t size) { return observe_calloc(n, size); }
void *realloc(void *p, size_t n) { return observe_realloc(p, n); }
void *aligned_alloc(size_t align, size_t n) {
  return observe_aligned_alloc(align, n);
}
void free(void *p) { observe_free(p); }

// Vx function values retain the language's 64-bit usize at indirect calls.
void *invoke(void *(*f)(uint64_t), uint64_t n) { return f(n); }

void abort(void) { __builtin_trap(); }
ptrdiff_t write(int fd, const void *p, size_t n) {
  return observe_write(fd, p, n);
}
